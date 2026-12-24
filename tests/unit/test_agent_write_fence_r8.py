"""SW-16b — the write fence of an agent session, behind ``AGENT_WRITE_FENCE_ORGS``.

Spec: ``project-docs/specs/agent_coordination.md`` SW-16b.

Two halves.

**Database-free (always runs).** The code of the 403 is one value at the
gateway and at the edge. ``_written`` maps it to the fixed text before any
per-tool text. The flag reader. The owned end of a link. Each fenced route
calls its check.

**R8 (a real database, as a NON-privileged role).** The edge calls the REAL
gateway app. Each test makes its own connection, so the held tasks of one
test never fence another. It proves each "Done when" case of the spec:

* D1. An agent that holds A makes A1 and A2 under A, and sets A2 blocked by
  A1. ``test_the_holder_splits_its_task_and_a_sibling_is_refused``.
* D2. The same agent gets 403 ``outside_write_fence`` on sibling B, and B
  does not change. The same test.
* D3. The same fan-out again gives ``created: false``, and A still has two
  subtasks and one link. The same test.
* D4. A comment on the parent of A works, and on the grandparent it does not.
  ``test_a_comment_goes_on_the_parent_and_not_above_it``.
* D5. ``X blocks A1`` works, ``A1 blocks B`` does not, ``A1 affects B`` works.
  ``test_a_link_goes_by_its_owned_end``.
* D6. ``create_task`` under B is refused, and with no parent it works.
  ``test_a_subtask_needs_a_parent_inside_and_a_top_task_is_free``.
* D7. ``update_tasks`` with A1 and B changes A1, and B fails with ``tried``
  true. ``test_update_tasks_changes_the_inside_item_only``.
* D8. A person changes B, and an agent that holds no task changes B.
  ``test_a_person_and_an_agent_that_holds_nothing_are_free``.
* D9. Flag off, the holder of A changes B. ``test_with_the_flag_off_the_holder_is_free``.
* D10. A hidden task answers 404, not 403. ``test_a_hidden_task_is_a_404_and_never_a_403``.
* D11. One session that holds A and C changes a subtask of each.
  ``test_a_session_that_holds_two_tasks_has_both_fences``.
* D12. With SW-7 keys, another session of the same connection that holds
  nothing changes B. ``test_another_session_of_the_connection_is_free``.

Run::

    bash scripts/dev_db.sh
    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_write_fence_r8.py -v -rs

**The mutations (R7).** ``G`` is ``apps/services/gateway/gateway/routes/projects``,
``E`` is ``apps/services/agent_edge/agent_edge``.

* F1. ``G/tasks.py``: ``patch_task`` drops ``check_task``. D2.
* F2. ``G/write_fence.py``: ``_FENCE_SQL`` climbs no step. D1 (A1 under A
  is inside only by the climb of the moves and the links).
* F3. ``G/write_fence.py``: ``check_comment`` drops ``parents_ok``. D4.
* F4. ``G/write_fence.py``: ``owned_end`` returns the source for ``blocks``. D5.
* F5. ``G/write_fence.py``: ``_binds`` skips ``fence_on``. D9.
* F6. ``G/write_fence.py``: ``_outside`` treats a session with no held task as
  fenced. D8.
* F7. ``G/tasks.py``: ``patch_task`` checks the fence before the visibility
  load. D10.
* F8. ``E/tools.py``: ``_written`` loses the fence map. D2 and the edge half.
* F9. ``G/relations.py``: ``held_tasks_sql`` drops the session key arm. D12.
"""
from __future__ import annotations

import inspect
import json
import uuid
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import agent_signing
from acb_common import get_settings
from agent_edge import tools
from agent_edge.gateway_client import Answer
from sqlalchemy import text

from tests.unit import test_mcp_edge_task_writes as t
from tests.unit import test_mcp_edge_writes as w
from tests.unit.test_mcp_edge_assignees import world  # noqa: F401  (the fixture)

_DB_GATE = w._DB_GATE
live_app = t.live_app
live = t.live
redis_fake = t.redis_fake
_mcp = t._mcp
_text = w._text

ID_A = "00000000-0000-4000-8000-0000000000a1"
ID_B = "00000000-0000-4000-8000-0000000000b2"


# ═══════════════════════════════════════════════════════════════════════════
# Database-free
# ═══════════════════════════════════════════════════════════════════════════


class TestTheEdgeText:
    def test_the_code_is_one_value_at_the_gateway_and_the_edge(self):
        from gateway.routes.projects import write_fence

        assert tools.WRITE_FENCE_CODE == write_fence.WRITE_FENCE == "outside_write_fence"

    def test_written_maps_the_fence_before_any_tool_text(self):
        detail = {"error": "outside_write_fence", "message": "gateway words"}
        answer = Answer(status=403, body={"detail": detail})
        with pytest.raises(tools.ToolError) as caught:
            tools._written(answer, tools.TEXT_TASK_NOT_FOUND,
                           texts={403: "a text of the tool"},
                           coded={"outside_write_fence": "a coded text"},
                           coded_statuses=(403,))
        assert caught.value.text == tools.TEXT_WRITE_FENCE
        assert "write fence" in caught.value.text
        assert "gateway words" not in caught.value.text

    def test_another_403_keeps_its_own_text(self):
        answer = Answer(status=403, body={"detail": {"error": "outside_apps"}})
        with pytest.raises(tools.ToolError) as caught:
            tools._written(answer, tools.TEXT_TASK_NOT_FOUND, texts={403: "own text"})
        assert caught.value.text == "own text"


class TestTheGatewayHalf:
    def test_the_flag_reader(self, monkeypatch):
        from gateway.routes.projects.write_fence import fence_on

        settings = get_settings()
        monkeypatch.setattr(settings, "agent_write_fence_orgs", "")
        assert not fence_on("acme")
        monkeypatch.setattr(settings, "agent_write_fence_orgs", " ACME , globex")
        assert fence_on("acme") and fence_on("Globex ") and not fence_on("initech")
        assert not fence_on(None) and not fence_on("")
        monkeypatch.setattr(settings, "agent_write_fence_orgs", "*")
        assert fence_on("anything")

    def test_the_owned_end_of_a_link(self):
        from gateway.routes.projects.write_fence import owned_end

        assert owned_end("s", "t", "blocks") == "t"
        for kind in ("affects", "relates_to", "duplicates"):
            assert owned_end("s", "t", kind) == "s"

    async def test_a_person_costs_no_query(self, monkeypatch):
        from types import SimpleNamespace

        from gateway.routes.projects import write_fence

        monkeypatch.setattr(get_settings(), "agent_write_fence_orgs", "*")

        class NoDb:
            async def execute(self, *_a, **_k):
                raise AssertionError("a person reads nothing")

        person = SimpleNamespace(agent=None, organization_id="acme", email="p@x.test")
        await write_fence.check_task(NoDb(), person, ID_A)
        await write_fence.check_comment(NoDb(), person, ID_A)
        await write_fence.check_parent(NoDb(), person, None)
        await write_fence.check_link(NoDb(), person, ID_A, ID_B, "blocks")

    @pytest.mark.parametrize(("module", "route", "check"), [
        ("tasks", "patch_task", "check_task"),
        ("tasks", "move_task", "check_parent"),
        ("tasks", "create_task_in", "check_parent"),
        ("tasks", "agent_delete_task", "check_task"),
        ("tasks", "set_assignees", "check_task"),
        ("tasks", "create_link", "check_link"),
        ("tasks", "delete_link", "check_link_removal"),
        ("move", "move_tasks", "check_task"),
        ("activities", "add_comment", "check_comment"),
        ("activities", "edit_comment", "check_comment"),
        ("activities", "delete_comment", "check_comment"),
        ("refs", "add_ref", "check_task"),
        ("epic_contract", "put_epic_contract", "check_task"),
        ("checks", "report_check", "check_task"),
        ("attachments", "attach_file", "check_task"),
        ("agent_runs", "request_task_archive", "check_task"),
        # MCP-G28b, task 5872: the batch path of update_tasks. `_judge` is its
        # visibility load: the hidden, archived and stale refusals.
        ("batch", "_write_set", "outside_of"),
    ])
    def test_each_fenced_route_calls_its_check_after_the_visibility_load(
            self, module, route, check):
        import importlib

        mod = importlib.import_module(f"gateway.routes.projects.{module}")
        fn = getattr(mod, route)
        source = inspect.getsource(inspect.unwrap(fn))
        at = source.find(f"await {check}(")
        assert at != -1, (module, route, check)
        # The visibility load comes first, so a hidden task stays a 404.
        seen = max(source.find("load_visible_task("), source.find("_load_agent_comment("),
                   source.find("_plan("), source.find("_judge("))
        assert -1 < seen < at, (module, route)

    def test_the_batch_path_refuses_then_fences_then_writes(self):
        """Task 5872. In the one transaction of the batch path, the hidden,
        archived and stale refusals come first, then the fence of the items
        that passed them, then the one write of the items that are left."""
        from gateway.routes.projects import batch

        judge = inspect.getsource(batch._judge)
        for code in ("ITEM_NOT_FOUND", "ITEM_ARCHIVED", "ITEM_STALE"):
            assert f"item.error = {code}" in judge, code
        assert "outside_of" not in judge
        source = inspect.getsource(batch._write_set)
        judged = source.find("passing = _judge(items, rows)")
        fenced = source.find("blocked = await outside_of(db, user, [item.key for item in passing])")
        kept = source.find("passing = [item for item in passing if item.error is None]")
        write = source.find("text(_WRITE_SQL)")
        assert -1 < judged < fenced < kept < write, (judged, fenced, kept, write)
        assert source.count("await outside_of(") == 1
        assert source.count("_WRITE_SQL") == 1


# ═══════════════════════════════════════════════════════════════════════════
# R8: the real gateway app
# ═══════════════════════════════════════════════════════════════════════════


@pytest.fixture
def fence(monkeypatch, live):
    """The runs flag on, and the fence on for the org of the world."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.setattr(settings, "agent_write_fence_orgs", live.org)
    return settings


def _fence_off(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_write_fence_orgs", "")


def _fence_back(monkeypatch, live) -> None:
    monkeypatch.setattr(get_settings(), "agent_write_fence_orgs", live.org)


def _agent(live) -> str:
    """A fresh write connection, so no held task of another test fences it."""
    name = f"fence-{uuid.uuid4().hex[:8]}"
    live.c[name], live.tok[name] = live.seeder.connection(scopes=w.WRITE_SCOPES)
    return name


def _task(live, title: str, parent: str | None = None, project: str | None = None,
          status: str | None = None) -> str:
    made = live.task(project or live.team, status or live.s.todo, title)
    if parent is not None:
        live.seeder.one("UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid)"
                        " WHERE id = CAST(:t AS uuid) RETURNING id", p=parent, t=made)
    return made


def _tree(live, label: str) -> Any:
    """G, P under G, and A and B under P."""
    g = _task(live, f"sw16b {label} G")
    p = _task(live, f"sw16b {label} P", g)
    a = _task(live, f"sw16b {label} A", p)
    b = _task(live, f"sw16b {label} B", p)
    return g, p, a, b


async def _read(live, name: str, task: str) -> dict[str, Any]:
    got = await _mcp(live, name, "get_task", {"task_id": task})
    assert got["isError"] is False, got
    return got["structuredContent"]["task"]


async def _claim(live, name: str, task: str) -> None:
    version = (await _read(live, name, task))["version"]
    claimed = await _mcp(live, name, "claim_task", {
        "task_id": task, "expected_version": version})
    assert claimed["isError"] is False, claimed


async def _retitle(live, name: str, task: str, title: str) -> dict[str, Any]:
    version = (await _read(live, name, task))["version"]
    return await _mcp(live, name, "update_task", {
        "task_id": task, "expected_version": version, "title": title})


def _title(live, task: str) -> str:
    return str(t._row(live, task).title)


def _children(live, task: str) -> list[str]:
    with live.admin.begin() as c:
        return [str(r[0]) for r in c.execute(text(
            "SELECT id FROM pm_tasks WHERE parent_task_id = CAST(:t AS uuid)"
            " ORDER BY created_at, id"), {"t": task})]


def _links(live, task: str) -> list[Any]:
    with live.admin.begin() as c:
        return list(c.execute(text(
            "SELECT id, source_task_id, target_task_id, link_type FROM pm_task_links"
            " WHERE source_task_id = CAST(:t AS uuid) OR target_task_id = CAST(:t AS uuid)"),
            {"t": task}))


def _refused(result: dict[str, Any]) -> bool:
    return result["isError"] is True and _text(result) == tools.TEXT_WRITE_FENCE


async def _signed(live, name: str, method: str, path: str, *,
                  body: dict[str, Any] | None = None, query: str = "",
                  session: str | None = None) -> httpx.Response:
    """One signed request of connection *name* to the gateway app, with the
    SW-7 session key *session*."""
    from gateway.main import app as gateway_app

    raw = json.dumps(body).encode() if body is not None else b""
    sent = agent_signing.signed_headers(
        w.KEY, organization_id=live.org, connection_id=live.c[name], actor_via=t.R8_VIA,
        method=method, path=path, query=query, body=raw, session=session)
    if body is not None:
        sent["Content-Type"] = "application/json"

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path + (f"?{query}" if query else ""),
                                        headers=sent, content=raw)
    return await t._in_scope(live, go)


def _plant_run(live, name: str, task: str, session: str | None) -> str:
    """One open run of the member on connection *name*, with *session*."""
    return str(live.seeder.one(
        "INSERT INTO pm_agent_runs (organization_id, task_id, member_email, connection_id,"
        " client_via, status, started_by, started_at, last_activity_at,"
        " last_agent_activity_at, session_key) VALUES (CAST(:o AS uuid),"
        " CAST(:t AS uuid), :m, CAST(:c AS uuid), :via, 'in_progress', :via,"
        " now(), now(), now(), :sk) RETURNING id",
        o=live.org, t=task, m=w.MEMBER, c=live.c[name], via=t.R8_VIA, sk=session))


def _is_fence_403(r: httpx.Response) -> bool:
    if r.status_code != 403:
        return False
    detail = r.json().get("detail")
    return isinstance(detail, dict) and detail.get("error") == "outside_write_fence"


class TestTheFenceOnARealDatabase:
    pytestmark = _DB_GATE

    async def test_the_holder_splits_its_task_and_a_sibling_is_refused(self, live, fence):
        _, _, a, b = _tree(live, "split")
        me = _agent(live)
        await _claim(live, me, a)
        short = (await _read(live, me, a))["short_id"]
        assert short.startswith("mt-") and len(short) == 11

        # D1: two subtasks under A, each with the key of the step, and a link.
        made = []
        for step in (1, 2):
            got = await _mcp(live, me, "create_task", {
                "project_id": live.team, "title": f"sw16b split A{step}",
                "parent_task_id": a, "idempotency_key": f"{short}:{step}"})
            assert got["isError"] is False, got
            assert got["structuredContent"]["created"] is True
            made.append(got["structuredContent"]["task"]["id"])
        a1, a2 = made
        linked = await _mcp(live, me, "add_task_link", {
            "task_id": a1, "target_task_id": a2, "link_type": "blocks"})
        assert linked["isError"] is False, linked
        renamed = await _retitle(live, me, a1, "sw16b split A1 renamed")
        assert renamed["isError"] is False, renamed

        # D2: the sibling B is outside, the tool names the fence, B stays.
        refused = await _retitle(live, me, b, "sw16b split B renamed")
        assert _refused(refused), refused
        assert "write fence" in _text(refused)
        assert _title(live, b) == "sw16b split B"
        # The gateway answers the coded 403.
        r = await _signed(live, me, "PATCH", f"/projects/tasks/{b}", body={"title": "x"})
        assert _is_fence_403(r), r.text
        assert _title(live, b) == "sw16b split B"

        # D3: the same fan-out again makes no second tree.
        for step, first in ((1, a1), (2, a2)):
            again = await _mcp(live, me, "create_task", {
                "project_id": live.team, "title": f"sw16b split A{step}",
                "parent_task_id": a, "idempotency_key": f"{short}:{step}"})
            assert again["isError"] is False, again
            assert again["structuredContent"]["created"] is False
            assert again["structuredContent"]["task"]["id"] == first
        assert sorted(_children(live, a)) == sorted([a1, a2])
        assert len(_links(live, a1)) == 1

    async def test_a_move_keeps_the_task_and_its_new_parent_inside(self, live, fence):
        _, p, a, b = _tree(live, "move")
        me = _agent(live)
        await _claim(live, me, a)
        a1 = _task(live, "sw16b move A1", a)
        a2 = _task(live, "sw16b move A2", a)
        # Inside to inside works.
        version = (await _read(live, me, a2))["version"]
        moved = await _mcp(live, me, "update_task", {
            "task_id": a2, "expected_version": version, "parent_task_id": a1})
        assert moved["isError"] is False, moved
        assert str(t._row(live, a2).parent_task_id) == a1
        # A new parent outside the fence is refused, and so is no parent.
        for parent in (b, p, None):
            version = (await _read(live, me, a2))["version"]
            out = await _mcp(live, me, "update_task", {
                "task_id": a2, "expected_version": version, "parent_task_id": parent})
            assert _refused(out), (parent, out)
            assert str(t._row(live, a2).parent_task_id) == a1
        # The bulk move refuses a task outside, after `_plan` and before the
        # audience rule. The member made B, so the move authority of `_plan`
        # lets the move go on to the fence.
        live.seeder.one("UPDATE pm_tasks SET created_by = :m WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", m=w.MEMBER, t=b)
        r = await _signed(live, me, "POST", "/projects/tasks/move", body={
            "task_ids": [b], "destination_project_id": live.other, "accepted_drops": []})
        assert _is_fence_403(r), r.text
        assert str(t._row(live, b).project_id) == live.team

    async def test_a_comment_goes_on_the_parent_and_not_above_it(
            self, live, fence, monkeypatch):
        g, p, a, b = _tree(live, "comment")
        me = _agent(live)
        await _claim(live, me, a)
        # D4.
        up = await _mcp(live, me, "add_comment", {
            "task_id": p, "body": "A note for the parent.",
            "idempotency_key": f"c-{uuid.uuid4().hex}"})
        assert up["isError"] is False, up
        too_far = await _mcp(live, me, "add_comment", {
            "task_id": g, "body": "A note for the grandparent.",
            "idempotency_key": f"c-{uuid.uuid4().hex}"})
        assert _refused(too_far), too_far
        sibling = await _mcp(live, me, "add_comment", {
            "task_id": b, "body": "A note for the sibling.",
            "idempotency_key": f"c-{uuid.uuid4().hex}"})
        assert _refused(sibling), sibling
        r = await _signed(live, me, "POST", f"/projects/tasks/{g}/comments",
                          body={"body": "x"})
        assert _is_fence_403(r), r.text
        # The edit and the delete of an own comment on G, made while the flag
        # was off, take the same rule.
        _fence_off(monkeypatch)
        made = await _signed(live, me, "POST", f"/projects/tasks/{g}/comments",
                             body={"body": "Made before the fence."})
        assert made.status_code == 201, made.text
        comment = made.json()["id"]
        _fence_back(monkeypatch, live)
        edit = await _signed(live, me, "PATCH", f"/projects/comments/{comment}",
                             body={"body": "Changed."})
        assert _is_fence_403(edit), edit.text
        gone = await _signed(live, me, "DELETE", f"/projects/comments/{comment}")
        assert _is_fence_403(gone), gone.text
        with live.admin.begin() as c:
            row = c.execute(text("SELECT body, deleted_at FROM pm_activities"
                                 " WHERE id = CAST(:i AS uuid)"), {"i": comment}).one()
        assert row.body == "Made before the fence." and row.deleted_at is None

    async def test_a_link_goes_by_its_owned_end(self, live, fence, monkeypatch):
        _, _, a, b = _tree(live, "link")
        x = _task(live, "sw16b link X")
        me = _agent(live)
        await _claim(live, me, a)
        a1 = _task(live, "sw16b link A1", a)
        # D5. X blocks A1: the owned end is A1, the task that waits.
        ok = await _mcp(live, me, "add_task_link", {
            "task_id": x, "target_task_id": a1, "link_type": "blocks"})
        assert ok["isError"] is False, ok
        # A1 blocks B: the owned end is B.
        out = await _mcp(live, me, "add_task_link", {
            "task_id": a1, "target_task_id": b, "link_type": "blocks"})
        assert _refused(out), out
        # A1 affects B: the owned end is the source, A1.
        note = await _mcp(live, me, "add_task_link", {
            "task_id": a1, "target_task_id": b, "link_type": "affects",
            "note": "The fence test changes the column that B reads."})
        assert note["isError"] is False, note
        assert sorted(r.link_type for r in _links(live, b)) == ["affects"]
        # A removal takes the same rule.
        removed = await _mcp(live, me, "remove_task_link", {
            "task_id": x, "link_id": ok["structuredContent"]["link_id"]})
        assert removed["isError"] is False, removed
        _fence_off(monkeypatch)
        made = await _mcp(live, me, "add_task_link", {
            "task_id": a1, "target_task_id": b, "link_type": "blocks"})
        assert made["isError"] is False, made
        _fence_back(monkeypatch, live)
        kept = await _mcp(live, me, "remove_task_link", {
            "task_id": a1, "link_id": made["structuredContent"]["link_id"]})
        assert _refused(kept), kept
        assert "blocks" in {r.link_type for r in _links(live, b)}

    async def test_a_subtask_needs_a_parent_inside_and_a_top_task_is_free(self, live, fence):
        _, _, a, b = _tree(live, "create")
        me = _agent(live)
        await _claim(live, me, a)
        # D6.
        under_b = await _mcp(live, me, "create_task", {
            "project_id": live.team, "title": "sw16b create under B",
            "parent_task_id": b})
        assert _refused(under_b), under_b
        assert _children(live, b) == []
        top = await _mcp(live, me, "create_task", {
            "project_id": live.team, "title": "sw16b create top"})
        assert top["isError"] is False, top
        assert top["structuredContent"]["created"] is True

    async def test_update_tasks_changes_the_inside_item_only(self, live, fence):
        _, _, a, b = _tree(live, "bulk")
        me = _agent(live)
        await _claim(live, me, a)
        a1 = _task(live, "sw16b bulk A1", a)
        # D7.
        got = await _mcp(live, me, "update_tasks", {"updates": [
            {"task_id": a1, "expected_version": (await _read(live, me, a1))["version"],
             "title": "sw16b bulk A1 renamed"},
            {"task_id": b, "expected_version": (await _read(live, me, b))["version"],
             "title": "sw16b bulk B renamed"},
        ]})
        assert got["isError"] is False, got
        rows = {r["task_id"]: r for r in got["structuredContent"]["results"]}
        assert rows[a1]["ok"] is True
        assert rows[b]["ok"] is False and rows[b]["tried"] is True
        assert rows[b]["error"] == tools.TEXT_WRITE_FENCE
        assert _title(live, a1) == "sw16b bulk A1 renamed"
        assert _title(live, b) == "sw16b bulk B"

    async def test_a_person_and_an_agent_that_holds_nothing_are_free(self, live, fence):
        _, _, a, b = _tree(live, "free")
        me = _agent(live)
        await _claim(live, me, a)
        assert _refused(await _retitle(live, me, b, "sw16b free B no"))
        # D8: the member in the app.
        r = await t._send(live, "PATCH", f"/projects/tasks/{b}",
                          body={"title": "sw16b free B by a person"}, signed=None)
        assert r.status_code == 200, r.text
        assert _title(live, b) == "sw16b free B by a person"
        # An agent that holds no task.
        idle = _agent(live)
        done = await _retitle(live, idle, b, "sw16b free B by an idle agent")
        assert done["isError"] is False, done
        assert _title(live, b) == "sw16b free B by an idle agent"

    async def test_with_the_flag_off_the_holder_is_free(self, live, fence, monkeypatch):
        _, _, a, b = _tree(live, "off")
        me = _agent(live)
        await _claim(live, me, a)
        # D9.
        _fence_off(monkeypatch)
        done = await _retitle(live, me, b, "sw16b off B renamed")
        assert done["isError"] is False, done
        assert _title(live, b) == "sw16b off B renamed"
        under_b = await _mcp(live, me, "create_task", {
            "project_id": live.team, "title": "sw16b off under B", "parent_task_id": b})
        assert under_b["isError"] is False, under_b

    async def test_a_hidden_task_is_a_404_and_never_a_403(self, live, fence):
        _, _, a, _ = _tree(live, "hidden")
        me = _agent(live)
        await _claim(live, me, a)
        seeder = live.seeder
        hidden_project = seeder.project("sw16b hidden", in_space=True)
        for node in (hidden_project, seeder.root(hidden_project)):
            seeder.one("DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)"
                       " AND subject = :s RETURNING project_id", p=node, s=w.MEMBER)
        hidden_status = seeder.status(hidden_project, "To do", "todo", 0)
        hidden = seeder.task(hidden_project, hidden_status, "sw16b hidden task")
        # D10.
        r = await _signed(live, me, "PATCH", f"/projects/tasks/{hidden}",
                          body={"title": "x"})
        assert r.status_code == 404, r.text
        comment = await _signed(live, me, "POST", f"/projects/tasks/{hidden}/comments",
                                body={"body": "x"})
        assert comment.status_code == 404, comment.text
        under = await _mcp(live, me, "create_task", {
            "project_id": live.team, "title": "sw16b under hidden",
            "parent_task_id": hidden})
        assert under["isError"] is True and _text(under) != tools.TEXT_WRITE_FENCE
        assert _title(live, hidden) == "sw16b hidden task"

    async def test_a_session_that_holds_two_tasks_has_both_fences(self, live, fence):
        _, _, a, b = _tree(live, "two")
        c_ = _task(live, "sw16b two C")
        me = _agent(live)
        # D11. One session (no SW-7 key) with two open runs.
        _plant_run(live, me, a, None)
        _plant_run(live, me, c_, None)
        a1 = _task(live, "sw16b two A1", a)
        c1 = _task(live, "sw16b two C1", c_)
        for task, title in ((a1, "sw16b two A1 renamed"), (c1, "sw16b two C1 renamed")):
            done = await _retitle(live, me, task, title)
            assert done["isError"] is False, done
            assert _title(live, task) == title
        assert _refused(await _retitle(live, me, b, "sw16b two B renamed"))

    async def test_another_session_of_the_connection_is_free(self, live, fence):
        _, _, a, b = _tree(live, "session")
        me = _agent(live)
        held, other = agent_signing.new_nonce(), agent_signing.new_nonce()
        _plant_run(live, me, a, held)
        # D12. The session that holds A is fenced.
        r = await _signed(live, me, "PATCH", f"/projects/tasks/{b}",
                          body={"title": "sw16b session B by the holder"}, session=held)
        assert _is_fence_403(r), r.text
        a1 = _task(live, "sw16b session A1", a)
        inside = await _signed(live, me, "PATCH", f"/projects/tasks/{a1}",
                               body={"title": "sw16b session A1 renamed"}, session=held)
        assert inside.status_code == 200, inside.text
        # Another session of the same connection holds nothing.
        free = await _signed(live, me, "PATCH", f"/projects/tasks/{b}",
                             body={"title": "sw16b session B by another"}, session=other)
        assert free.status_code == 200, free.text
        assert _title(live, b) == "sw16b session B by another"

    async def test_the_other_task_routes_refuse_outside_the_fence(self, live, fence):
        _, _, a, b = _tree(live, "routes")
        me = _agent(live)
        await _claim(live, me, a)
        before = t._row(live, b).updated_at
        sent = [
            await _signed(live, me, "PUT", f"/projects/tasks/{b}/assignees",
                          body={"assignees": [w.MEMBER]}),
            await _signed(live, me, "POST", f"/projects/tasks/{b}/refs",
                          body={"url": "https://github.com/acme/app/pull/7"},
                          query="refresh=false"),
            await _signed(live, me, "POST", f"/projects/tasks/{b}/archive-request",
                          body={"idempotency_key": f"arch-{uuid.uuid4().hex}"}),
        ]
        for r in sent:
            assert _is_fence_403(r), (r.request.url, r.status_code, r.text)
        with live.admin.begin() as c:
            assert c.execute(text("SELECT count(*) FROM pm_task_assignees"
                                  " WHERE task_id = CAST(:t AS uuid)"), {"t": b}).scalar() == 0
            assert c.execute(text("SELECT count(*) FROM pm_task_refs"
                                  " WHERE task_id = CAST(:t AS uuid)"), {"t": b}).scalar() == 0
            assert c.execute(text("SELECT count(*) FROM pm_agent_runs"
                                  " WHERE task_id = CAST(:t AS uuid)"), {"t": b}).scalar() == 0
        assert t._row(live, b).updated_at == before
