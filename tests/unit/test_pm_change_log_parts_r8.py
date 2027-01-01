"""LOG-5 (task 7217, WS-39): the log of the other tables of a project and a task.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.5 to §3.8a.7 and the
LOG-5 line under "Done when". R8: a real Postgres, set with
``TENANT_LADDER_DATABASE_URL``. The requests go through the real gateway app as a
NON-privileged role.

The eleven tables hold a status, a type, a custom field, a tag, a link, a repeat rule,
an epic contract, a pinned page, an answer stand-in, a policy and a rule for agents.

**The criteria**, each with the change that turns it red (R7):

1. Each act of a member on one of them writes ONE row with the member, the old and the
   new value, and the names. A new order and a read note write none. M1: drop a
   trigger, or remove a name from ``c_left``.
2. A tag rename over 40 tasks writes one tag row and 40 task rows with one ``tx_id``.
   A status delete shows where each task went.
3. A row with no project belongs to the organization, and it is shared. M3: treat it as
   in doubt.
4. The row of a private project, and a link with one private task, is private. M4: read
   the first task of the link only.
5. A cascade writes no row of its own. The `delete` row of the project holds its
   fields, tags, repeat rules, pins, policies and rules, and the row of the task holds its contract and its
   repeat rule. M5: no parent test, or the old ``pm_change_log_*_parts``.
6. A link writes a row when one of its tasks stays, with the name and the private
   answer of the task that is gone. M6: read the live task only.
7. With no task to read, a row is private. M7: ``private := false``.
8. An organization with these rows can still be deleted.
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.access import invalidate
from acb_common import get_settings
from sqlalchemy import text

from tests.unit import test_pm_change_log_privacy_r8 as log4
from tests.unit import test_pm_change_log_r8 as log3
from tests.unit.test_mcp_edge_assignees import world  # noqa: F401  (a fixture)

pytestmark = log3.w._DB_GATE

live_app, live, redis_fake = log3.live_app, log3.live, log3.redis_fake
member_db, script = log3.member_db, log4.script
_last, _request, _mine, _set, MEMBER = (
    log3._last, log3._request, log3._mine, log3._set, log3.MEMBER)
_rows, _what, _sql, _task, _type, _personal = (
    log4._rows, log4._what, log4._sql, log4._task, log4._type, log4._personal)


@pytest.fixture(autouse=True)
def _settings(live) -> None:
    """MEMBER may change the settings of a project: its lanes, types, fields and tags."""
    live.seeder.one(
        "INSERT INTO org_role_permission (role_id, permission) SELECT id,"
        " 'projects:settings:write' FROM org_role WHERE organization_id = CAST(:o AS uuid)"
        " AND slug = :s ON CONFLICT DO NOTHING RETURNING role_id",
        o=live.org, s="mcpw-" + MEMBER.split("@")[0])
    invalidate(MEMBER)


PARTS = ("status", "type", "field", "tag", "link", "repeat", "contract", "authority", "stand_in",
         "policy", "guidance")


def _id(live, sql: str, **params: Any) -> str:
    return str(live.seeder.one(sql, o=live.org, **params))


def _tag(live, project: str | None, name: str) -> str:
    return _id(live, "INSERT INTO pm_tags (organization_id, project_id, name, created_by) VALUES"
                     " (CAST(:o AS uuid), CAST(:p AS uuid), :n, 'x') RETURNING id",
               p=project, n=name)


def _field(live, project: str | None, key: str) -> str:
    return _id(live, "INSERT INTO pm_custom_fields (organization_id, project_id, field_key, name,"
                     " field_type, created_by) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :k,"
                     " :k, 'text', 'x') RETURNING id", p=project, k=key)


def _repeat(live, project: str, task: str | None = None) -> str:
    rid = _id(live, "INSERT INTO pm_recurrences (organization_id, project_id, freq, created_by)"
                    " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), 'daily', 'x') RETURNING id",
              p=project)
    if task:
        _sql(live, "UPDATE pm_tasks SET recurrence_id = CAST(:r AS uuid)"
                   " WHERE id = CAST(:t AS uuid)", r=rid, t=task)
    return rid


def _link(live, source: str, target: str) -> str:
    return _id(live, "INSERT INTO pm_task_links (organization_id, source_task_id, target_task_id,"
                     " link_type, created_by) VALUES (CAST(:o AS uuid), CAST(:s AS uuid),"
                     " CAST(:t AS uuid), 'blocks', 'x') RETURNING id", s=source, t=target)


def _contract(live, task: str, outcome: str) -> None:
    _id(live, "INSERT INTO pm_epic_contracts (organization_id, task_id, outcome) VALUES"
              " (CAST(:o AS uuid), CAST(:t AS uuid), :w) RETURNING task_id", t=task, w=outcome)


def _pin(live, project: str) -> tuple[str, str]:
    """A Knowledge page and its pin on the project."""
    space = _id(live, "INSERT INTO kb_spaces (organization_id, name, slug, kind) VALUES"
                      " (CAST(:o AS uuid), 'Pages', :s, 'company') RETURNING id", s=uuid.uuid4().hex[:12])
    page = _id(live, "INSERT INTO kb_pages (organization_id, space_id, title, author_email) VALUES"
                     " (CAST(:o AS uuid), CAST(:s AS uuid), 'Secret page title', 'x')"
                     " RETURNING id", s=space)
    return page, _id(live, "INSERT INTO pm_project_authorities (organization_id, project_id,"
                           " page_id, page_version, pinned_by) VALUES (CAST(:o AS uuid),"
                           " CAST(:p AS uuid), CAST(:g AS uuid), 1, 'x') RETURNING id",
                     p=project, g=page)


def _policy(live, project: str | None, value: str, version: int = 1) -> str:
    return _id(live, "INSERT INTO pm_agent_policies (organization_id, scope_kind, project_id, key,"
                     " value, version, written_by) VALUES (CAST(:o AS uuid),"
                     " CASE WHEN CAST(:p AS uuid) IS NULL THEN 'organization' ELSE 'project' END,"
                     " CAST(:p AS uuid), 'log5_key', to_jsonb(CAST(:v AS text)), :n, 'x')"
                     " RETURNING id", p=project, v=value, n=version)


def _guidance(live, project: str | None, body: str, version: int = 1) -> str:
    return _id(live, "INSERT INTO pm_agent_guidance (organization_id, project_id, version, body,"
                     " written_by) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :n, :b, 'x')"
                     " RETURNING id", p=project, b=body, n=version)


def _private(live, name: str) -> tuple[str, str, str]:
    """A personal project, its status and its owner. A person has one such root."""
    owner = f"log5-{uuid.uuid4().hex[:8]}@mcpwrites.test"
    return *_personal(live, name, owner), owner


def _in_project(live, name: str, *titles: str) -> tuple[str, str, list[str]]:
    pid = _mine(live, name)
    todo = live.seeder.status(pid, "To do", "todo", 0)
    return pid, todo, [live.seeder.task(pid, todo, each) for each in titles]


# ── 1. The acts of a member ─────────────────────────────────────────────────


async def test_1_each_act_writes_one_row(live, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "epic_contract_orgs", "*", raising=False)
    pid, _todo, [one, two] = _in_project(live, "Log5 acts", "Steel", "Bolts")
    live.seeder.status(pid, "Done", "done", 9)
    epic = _id(live, "INSERT INTO pm_task_types (project_id, name, is_epic, organization_id)"
                     " VALUES (CAST(:p AS uuid), 'Epic', true, CAST(:o AS uuid)) RETURNING id",
               p=live.seeder.root(pid))
    _sql(live, "UPDATE pm_tasks SET type_id = CAST(:y AS uuid) WHERE id = CAST(:t AS uuid)",
         y=epic, t=one)
    node = f"/projects/nodes/{pid}"

    # An agent that works for a member writes both names.
    with live.admin.begin() as c:
        c.execute(text("SELECT set_config('app.actor', 'agent:mira', true),"
                       " set_config('app.on_behalf_of', :m, true)"), {"m": MEMBER})
        tag = c.execute(text("INSERT INTO pm_tags (organization_id, name, created_by) VALUES"
                             " (CAST(:o AS uuid), :n, 'x') RETURNING id"),
                        {"o": live.org, "n": f"agent-{uuid.uuid4().hex[:6]}"}).scalar_one()
        c.execute(text("UPDATE pm_tags SET color = 'red' WHERE id = :i"), {"i": tag})
        c.execute(text("DELETE FROM pm_tags WHERE id = :i"), {"i": tag})
    rows = [r for r in _rows(live, 0, "tag") if r.entity_id == tag]
    assert [(r.action, r.actor, r.on_behalf_of) for r in rows] == [
        (a, "agent:mira", MEMBER) for a in ("create", "change", "delete")]

    async def act(kind: str, method: str, path: str, body: Any = None) -> Any:
        """The ONE row of these tables that this act writes."""
        seq = _last(live)
        got = (await _request(live, method, path, body)).json()
        rows = _rows(live, seq, *PARTS)
        assert _what(rows)[0][0] == kind and len(rows) == 1, _what(rows)
        assert (rows[0].actor, rows[0].channel, rows[0].is_private) == (MEMBER, "app", False)
        return rows[0], got

    row, _ = await act("status", "POST", f"{node}/statuses",
                       {"name": "Review", "category": "in_progress"})
    assert row.action == "create" and row.after["name"] == "Review"
    assert row.labels == {"title": "Review", "project": "Log5 acts"}
    lane = f"/projects/statuses/{row.entity_id}"
    row, _ = await act("status", "PATCH", lane, {"name": "Check"})
    assert (row.before, row.after) == ({"name": "Review"}, {"name": "Check"})
    row, _ = await act("status", "DELETE", lane)
    assert (row.action, row.before["name"], row.after) == ("delete", "Check", None)

    row, _ = await act("type", "POST", f"{node}/types", {"name": "Bug"})
    kind = f"/projects/types/{row.entity_id}"
    row, _ = await act("type", "PATCH", kind, {"name": "Fault"})
    assert (row.before, row.after) == ({"name": "Bug"}, {"name": "Fault"})
    row, _ = await act("type", "DELETE", kind)
    assert (row.action, row.labels["title"]) == ("delete", "Fault")

    row, _ = await act("field", "POST", f"{node}/fields",
                       {"field_key": "cost", "name": "Cost", "field_type": "number"})
    field = f"/projects/fields/{row.entity_id}"
    row, _ = await act("field", "PATCH", field, {"name": "Price"})
    assert (row.before, row.after) == ({"name": "Cost"}, {"name": "Price"})
    row, _ = await act("field", "DELETE", field)
    assert (row.action, row.before["field_key"]) == ("delete", "cost")

    row, _ = await act("tag", "POST", f"{node}/tags", {"name": "metal"})
    tag = f"/projects/tags/{row.entity_id}"
    row, _ = await act("tag", "PATCH", tag, {"color": "red"})
    assert row.after == {"color": "red"} and row.labels["title"] == "metal"
    row, _ = await act("tag", "DELETE", tag)
    assert (row.action, row.before["name"]) == ("delete", "metal")

    task = f"/projects/tasks/{one}"
    row, _ = await act("repeat", "PUT", f"{task}/recurrence", {"freq": "daily"})
    assert (row.action, row.after["freq"], row.labels["title"]) == ("create", "daily", "daily")
    row, _ = await act("repeat", "PUT", f"{task}/recurrence", {"freq": "daily", "interval": 3})
    assert (row.before, row.after) == ({"interval": 1}, {"interval": 3})
    row, _ = await act("repeat", "DELETE", f"{task}/recurrence")
    assert row.action == "delete" and row.before["interval"] == 3

    row, _ = await act("contract", "PUT", f"{task}/epic-contract",
                       {"epic_contract": {"outcome": "Steel in the yard", "acceptance": []}})
    assert (row.action, row.after["outcome"]) == ("create", "Steel in the yard")
    assert str(row.task_id) == str(row.entity_id) == one and str(row.project_id) == pid
    assert (row.labels["title"], row.labels["project"]) == ("Steel", "Log5 acts")
    row, _ = await act("contract", "PUT", f"{task}/epic-contract",
                       {"epic_contract": {"outcome": "Steel on the site", "acceptance": []}})
    assert row.before["outcome"] == "Steel in the yard"
    assert row.after["outcome"] == "Steel on the site"

    row, _ = await act("link", "POST", f"{task}/links",
                       {"target_task_id": two, "link_type": "blocks"})
    assert (str(row.task_id), row.entity_key, row.action) == (one, two, "create")
    assert (row.labels["title"], row.labels["target"], row.labels["link"]) == (
        "Steel", "Bolts", "blocks")
    row, _ = await act("link", "DELETE", f"{task}/links/{row.entity_id}")
    assert (row.action, row.before["target_task_id"]) == ("delete", two)


async def test_1_the_rules_and_the_access_lists_write_a_row(live) -> None:
    """The four tables of the owner's decision: a pin, a stand-in, a policy and a rule."""
    pid = _mine(live, "Log5 rules")
    seq = _last(live)
    page, pin = _pin(live, pid)
    _sql(live, "UPDATE pm_project_authorities SET state = 'removed', removed_by = 'y',"
               " removed_at = now() WHERE id = CAST(:i AS uuid)", i=pin)
    stand_in = _id(live, "INSERT INTO pm_answer_stand_ins (organization_id, giver, stand_in)"
                         " VALUES (CAST(:o AS uuid), 'log5-a@x.test', 'log5-b@x.test')"
                         " RETURNING id")
    _sql(live, "UPDATE pm_answer_stand_ins SET revoked_at = now(), revoked_by = 'log5-b@x.test'"
               " WHERE id = CAST(:i AS uuid)", i=stand_in)
    policy, rule = _policy(live, pid, "ask"), _guidance(live, pid, "Write short")
    _sql(live, "DELETE FROM pm_agent_guidance WHERE id = CAST(:i AS uuid)", i=rule)
    rows = _rows(live, seq)
    assert _what(rows) == [
        ("authority", "create", False), ("authority", "change", False),
        ("stand_in", "create", False), ("stand_in", "change", False),
        ("policy", "create", False), ("guidance", "create", False),
        ("guidance", "delete", False)]
    assert [str(r.entity_id) for r in rows] == [
        pin, pin, stand_in, stand_in, policy, rule, rule]
    # A page has its own readers, so its title is in no row.
    assert {r.entity_key for r in rows[:2]} == {page} and "Secret page" not in str(rows)
    assert (rows[1].before["state"], rows[1].after["state"], rows[1].after["removed_by"]) == (
        "active", "removed", "y")
    assert (rows[2].labels, rows[2].entity_key, rows[2].project_id) == (
        {"title": "log5-a@x.test"}, "log5-b@x.test", None)
    assert rows[3].after["revoked_by"] == "log5-b@x.test"
    assert (rows[4].after["value"], rows[4].labels) == (
        "ask", {"title": "log5_key", "project": "Log5 rules"})
    assert (rows[6].before["body"], rows[6].labels["title"]) == ("Write short", "guidance")


async def test_4_the_words_of_a_page_are_in_no_row(live) -> None:
    """A rule can quote a page of a narrow space, and the log has other readers."""
    pid = _mine(live, "Log5 quote")
    page, _pin_id = _pin(live, pid)
    seq = _last(live)
    for state in ("active", "retired"):
        key = str(uuid.uuid4())
        _id(live, "INSERT INTO pm_agent_guidance (organization_id, project_id, kind, rule_key,"
                  " body, written_by, proposed_by, level, state, quote, source_page_id,"
                  " source_page_version) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), 'rule',"
                  " CAST(:k AS uuid), :b, 'x', 'x', 'soft', :s, 'Words of the page',"
                  " CAST(:g AS uuid), 1) RETURNING id",
            p=pid, k=key, b=f"An {state} rule", s=state, g=page)
    rows = _rows(live, seq)
    assert _what(rows) == [("guidance", "create", False)] * 2
    assert {r.after["source_page_id"] for r in rows} == {page}
    await _request(live, "DELETE", f"/projects/nodes/{pid}")
    rows = _rows(live, seq)
    assert "Words of the page" not in str(rows)
    [project] = [r for r in rows if r.entity == "project"]
    # A retired rule has its own row already.
    assert [g["body"] for g in project.before["agent_guidance"]] == ["An active rule"]


async def test_1_a_new_order_and_a_read_note_write_none(live) -> None:
    pid, _todo, [one, two] = _in_project(live, "Log5 quiet", "One", "Two")
    _field(live, pid, "quiet")
    _repeat(live, pid)
    _link(live, one, two)
    seq = _last(live)
    _sql(live, "UPDATE pm_task_statuses SET position = position + 1, updated_at = now()")
    _sql(live, "UPDATE pm_custom_fields SET position = position + 1")
    _sql(live, "UPDATE pm_task_links SET note_read_at = now()")
    _sql(live, "UPDATE pm_tags SET name = 'x' WHERE false")
    _sql(live, "UPDATE pm_recurrences SET occurrences_made = occurrences_made + 1")
    assert _rows(live, seq) == []


# ── 2. One act over many tasks ──────────────────────────────────────────────


async def test_2_a_tag_rename_over_40_tasks_is_one_act(live) -> None:
    pid, _todo, tasks = _in_project(live, "Log5 rename", *(f"T{i}" for i in range(40)))
    tag = _tag(live, live.seeder.root(pid), "steel")
    _sql(live, "UPDATE pm_tasks SET tags = ARRAY['steel'] WHERE project_id = CAST(:p AS uuid)",
         p=pid)
    seq = _last(live)
    await _request(live, "PATCH", f"/projects/tags/{tag}", {"name": "iron"})
    rows = _rows(live, seq)
    assert sorted(_what(rows)) == [("tag", "change", False)] + [("task", "change", False)] * 40
    assert len({r.tx_id for r in rows}) == 1
    assert {str(r.task_id) for r in rows if r.task_id} == set(tasks)
    assert {(r.before.get("name"), r.after.get("name")) for r in rows if r.entity == "tag"} == {
        ("steel", "iron")}


async def test_2_a_status_delete_shows_where_each_task_went(live) -> None:
    pid, todo, tasks = _in_project(live, "Log5 lane", "A", "B")
    live.seeder.status(pid, "Done", "done", 2)
    other = live.seeder.status(pid, "Later", "todo", 1)
    seq = _last(live)
    await _request(live, "DELETE", f"/projects/statuses/{todo}?move_to={other}")
    rows = _rows(live, seq)
    assert len({r.tx_id for r in rows}) == 1
    moves = {str(r.task_id): (r.before["status_id"], r.after["status_id"], r.labels["status"])
             for r in rows if r.entity == "task"}
    assert moves == {t: (todo, other, "Later") for t in tasks}
    [gone] = [r for r in rows if r.entity == "status"]
    assert (gone.action, str(gone.entity_id), gone.before["name"]) == ("delete", todo, "To do")


# ── 3 and 4. Who may read the row ───────────────────────────────────────────


async def test_3_a_row_of_the_organization_is_shared(live) -> None:
    seq = _last(live)
    _tag(live, None, f"wide-{uuid.uuid4().hex[:6]}")
    _field(live, None, f"wide_{uuid.uuid4().hex[:6]}")
    _id(live, "INSERT INTO pm_task_types (name, organization_id) VALUES (:n, CAST(:o AS uuid))"
              " RETURNING id", n=f"Wide {uuid.uuid4().hex[:6]}")
    _sql(live, "DELETE FROM pm_tags WHERE project_id IS NULL AND name LIKE 'wide-%'")
    _policy(live, None, "wide")
    _guidance(live, None, "For each agent")
    rows = _rows(live, seq)
    assert _what(rows) == [("tag", "create", False), ("field", "create", False),
                           ("type", "create", False), ("tag", "delete", False),
                           ("policy", "create", False), ("guidance", "create", False)]
    assert all(r.project_id is None and "project" not in r.labels for r in rows)
    seq = _last(live)
    _id(live, "INSERT INTO pm_agent_policies (organization_id, scope_kind, scope_ref, key, value,"
              " written_by) VALUES (CAST(:o AS uuid), 'lane', 'forge', 'log5_lane', '1', 'x')"
              " RETURNING id")
    [lane] = _rows(live, seq)
    assert lane.after["scope_kind"] == "lane"
    assert lane.entity_key == lane.after["scope_ref"] == "forge"


async def test_4_the_row_of_a_private_project_is_private(live, member_db) -> None:
    pid, mine, owner = _private(live, "Log5 secret")
    seq = _last(live)
    task = live.seeder.task(pid, mine, "Secret plan")
    _type(live, pid, "Secret type")
    _tag(live, pid, "secret tag")
    _field(live, pid, "secret_field")
    _repeat(live, pid, task)
    _contract(live, task, "Secret outcome")
    _pin(live, pid)
    _policy(live, pid, "secret")
    _guidance(live, pid, "Secret rule")
    _sql(live, "UPDATE pm_tags SET name = 'secret two' WHERE project_id = CAST(:p AS uuid)", p=pid)
    _sql(live, "DELETE FROM pm_custom_fields WHERE project_id = CAST(:p AS uuid)", p=pid)
    rows = _rows(live, seq)
    assert {r.entity for r in rows} == {"task", "type", "tag", "field", "repeat", "contract",
                                        "authority", "policy", "guidance"}
    assert all(r.is_private and r.private_owner == owner for r in rows)
    assert member_db("SELECT 1 FROM pm_change_log WHERE seq > :s", s=seq) == []


@pytest.mark.parametrize("private_is", ["source", "target"])
async def test_4_a_link_with_one_private_task_is_private(live, member_db, private_is) -> None:
    pid, _todo, [shared] = _in_project(live, "Log5 open", "Open task")
    home, mine, _owner = _private(live, "Log5 hidden")
    hidden = live.seeder.task(home, mine, "Hidden task")
    ends = (hidden, shared) if private_is == "source" else (shared, hidden)
    seq = _last(live)
    link = _link(live, *ends)
    _sql(live, "UPDATE pm_task_links SET note = 'n' WHERE id = CAST(:i AS uuid)", i=link)
    _sql(live, "DELETE FROM pm_task_links WHERE id = CAST(:i AS uuid)", i=link)
    assert _what(_rows(live, seq)) == [
        ("link", a, True) for a in ("create", "change", "delete")]
    assert member_db("SELECT 1 FROM pm_change_log WHERE seq > :s", s=seq) == []
    assert str(_rows(live, seq)[0].project_id) == (home if private_is == "source" else pid)


async def test_4_a_link_that_leaves_private_work_gives_a_clean_shared_row(
    live, member_db) -> None:
    """A merge moves a link to another task. The shared row holds the new ends only."""
    _pid, _todo, [one, two] = _in_project(live, "Log5 ends", "One", "Two")
    home, mine, owner = _private(live, "Log5 start")
    hidden = live.seeder.task(home, mine, "Hidden start")
    link = _link(live, hidden, two)
    seq = _last(live)
    _sql(live, "UPDATE pm_task_links SET source_task_id = CAST(:s AS uuid)"
               " WHERE id = CAST(:i AS uuid)", s=one, i=link)
    _sql(live, "UPDATE pm_task_links SET source_task_id = CAST(:s AS uuid)"
               " WHERE id = CAST(:i AS uuid)", s=hidden, i=link)
    assert _what(_rows(live, seq)) == [
        ("link", "change", True), ("link", "became_shared", False),
        ("link", "change", True), ("link", "became_private", False)]
    assert [r.private_owner for r in _rows(live, seq)] == [owner, None, owner, None]
    seen = member_db("SELECT before, after, labels FROM pm_change_log WHERE seq > :s ORDER BY seq",
                     s=seq)
    assert len(seen) == 2
    assert hidden not in str(seen) and "Hidden" not in str(seen) and home not in str(seen)


# ── 5. A cascade ────────────────────────────────────────────────────────────


async def test_5_a_project_delete_keeps_the_parts_and_writes_no_row_for_them(live) -> None:
    pid, _todo, [one, two] = _in_project(live, "Log5 gone", "Beam", "Bolt")
    _type(live, pid, "Weld")
    _tag(live, pid, "heavy")
    _field(live, pid, "cost")
    rule = _repeat(live, pid, one)
    _contract(live, one, "A beam that holds")
    _link(live, one, two)
    page, _pin_id = _pin(live, pid)
    other, _gone = _pin(live, pid)
    seq = _last(live)
    # A page that goes takes its pin with it. The project stays, so the pin has a row.
    _sql(live, "DELETE FROM kb_pages WHERE id = CAST(:g AS uuid)", g=other)
    assert _what(_rows(live, seq)) == [("authority", "delete", False)]
    _sql(live, "UPDATE pm_project_authorities SET state = 'removed', removed_by = 'y',"
               " removed_at = now() WHERE id = CAST(:i AS uuid)", i=_pin(live, pid)[1])
    for n in (1, 2):
        _policy(live, pid, f"value {n}", n)
        _guidance(live, pid, f"Rule {n}", n)
    seq = _last(live)
    await _request(live, "DELETE", f"/projects/nodes/{pid}")
    rows = _rows(live, seq)
    assert not {r.entity for r in rows} & set(PARTS), _what(rows)
    [project] = [r for r in rows if r.entity == "project"]
    assert [s["name"] for s in project.before["statuses"]] == ["To do"]
    assert [y["name"] for y in project.before["types"]] == ["Weld"]
    assert [x["name"] for x in project.before["tags"]] == ["heavy"]
    assert [(f["key"], f["type"]) for f in project.before["fields"]] == [("cost", "text")]
    assert [(r["id"], r["freq"]) for r in project.before["repeats"]] == [(rule, "daily")]
    assert [(a["page_id"], a["state"]) for a in project.before["authorities"]] == [
        (page, "active")]
    assert [(v["key"], v["value"]) for v in project.before["agent_policies"]] == [
        ("log5_key", "value 2")]
    assert [g["body"] for g in project.before["agent_guidance"]] == ["Rule 2"]
    tasks = {str(r.task_id): r.before for r in rows if (r.entity, r.action) == ("task", "delete")}
    assert tasks[one]["contract"]["outcome"] == "A beam that holds"
    assert tasks[one]["repeat"]["id"] == rule
    assert not {"contract", "repeat"} & set(tasks[two])


async def test_5_a_task_delete_and_a_move_to_the_team_carry_the_parts(live, member_db) -> None:
    pid, todo, [one] = _in_project(live, "Log5 task", "Beam")
    rule = _repeat(live, pid, one)
    _contract(live, one, "It holds")
    seq = _last(live)
    _sql(live, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=one)
    [row] = _rows(live, seq)
    assert (row.entity, row.action) == ("task", "delete")
    assert (row.before["contract"]["outcome"], row.before["repeat"]["id"]) == ("It holds", rule)

    # A move out of private work. The repeat rule still sits in the private project.
    home, mine, _owner = _private(live, "Log5 draft")
    draft = live.seeder.task(home, mine, "Draft")
    _repeat(live, home, draft)
    _contract(live, draft, "For the team now")
    seq = _last(live)
    _sql(live, "UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id ="
               " CAST(:r AS uuid), status_id = CAST(:s AS uuid) WHERE id = CAST(:t AS uuid)",
         p=pid, r=live.seeder.root(pid), s=todo, t=draft)
    [after] = [r[0] for r in member_db(
        "SELECT after FROM pm_change_log WHERE seq > :s AND action = 'became_shared'", s=seq)]
    assert after["contract"]["outcome"] == "For the team now"
    assert "repeat" not in after and home not in str(after)


async def test_5_a_tree_delete_takes_no_repeat_rule_from_its_sealed_child(live) -> None:
    """The database deletes the sealed child first. Then the task of the parent goes."""
    pid, _todo, [one] = _in_project(live, "Log5 tree", "Open task")
    child = live.seeder.project("Log5 sealed")
    _set(live, child, "parent_project_id = CAST(:x AS uuid), sealed_at = now()", x=pid)
    _repeat(live, child, one)
    seq = _last(live)
    await _request(live, "DELETE", f"/projects/nodes/{pid}")
    [row] = [r for r in _rows(live, seq, "task") if r.action == "delete"]
    assert (str(row.task_id), row.is_private) == (one, False)
    assert "repeat" not in row.before and child not in str(row.before)


# ── 6 and 7. A task that is gone ────────────────────────────────────────────


@pytest.mark.parametrize("role", ["app", "owner of the tables"])
@pytest.mark.parametrize("gone_is", ["source", "target"])
@pytest.mark.parametrize("private", [False, True])
async def test_6_a_link_keeps_the_name_of_the_task_that_is_gone(
    live, member_db, gone_is, private, role) -> None:
    pid, todo, [stays] = _in_project(live, "Log5 stays", "Stays")
    home, owner = pid, None
    if private:
        home, todo, owner = _private(live, "Log5 leaves")
    gone = live.seeder.task(home, todo, "Leaves")
    link = _link(live, *((gone, stays) if gone_is == "source" else (stays, gone)))
    run = _sql if role != "app" else lambda _live, sql, **kw: member_db(sql, **kw)
    seq = _last(live)
    run(live, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=gone)
    [row] = _rows(live, seq, "link")
    assert (row.action, str(row.entity_id), row.is_private) == ("delete", link, private)
    names = (row.labels["title"], row.labels["target"])
    assert names == (("Leaves", "Stays") if gone_is == "source" else ("Stays", "Leaves"))
    assert row.private_owner == owner
    seen = member_db("SELECT 1 FROM pm_change_log WHERE seq > :s", s=seq)
    assert len(seen) == (0 if private else 2)


async def test_7_with_no_task_to_read_the_row_is_private(live) -> None:
    """An older act deleted the task, so its `delete` row has another ``tx_id``."""
    pid, _todo, [one] = _in_project(live, "Log5 doubt", "Doubt")
    _sql(live, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=one)
    with live.admin.begin() as c:
        got = c.execute(text("SELECT * FROM pm_change_log_task_place("
                             "CAST(:o AS uuid), CAST(:t AS uuid))"), {"o": live.org, "t": one}).one()
        assert (got.private, got.title, got.project, got.owner) == (True, None, None, None)
        # The same act, but of another organization.
        two = live.seeder.task(pid, live.seeder.status(pid, "Two", "todo", 3), "Two")
        c.execute(text("DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)"), {"t": two})
        sql = text("SELECT title, private FROM pm_change_log_task_place("
                   "CAST(:o AS uuid), CAST(:t AS uuid))")
        assert tuple(c.execute(sql, {"o": live.org, "t": two}).one()) == ("Two", False)
        assert tuple(c.execute(sql, {"o": str(uuid.uuid4()), "t": two}).one()) == (None, True)


async def test_7_the_script_tells_the_links_and_the_parts(live, script) -> None:
    pid, _todo, [one, two] = _in_project(live, "Log5 story", "First", "Second")
    _tag(live, pid, "story")
    _link(live, one, two)
    for task in (one, two):
        rows = await log4._read(live, script, live.org, "task", target=task, private=False)
        assert [(r.entity, r.action) for r in rows] == [("task", "create"), ("link", "create")]
    rows = await log4._read(live, script, live.org, "project", target=pid, private=False)
    assert {"project", "grant", "status", "tag"} == {r.entity for r in rows}
    assert "create tag: story in Log5 story" in "\n".join(map(script.show, rows))


async def test_8_an_organization_with_parts_can_still_be_deleted(live) -> None:
    org = str(uuid.uuid4())
    with live.admin.begin() as c:
        def one(sql: str, **kw: Any) -> str:
            return str(c.execute(text(sql + " RETURNING *"), {"o": org, **kw}).first()[0])

        one("INSERT INTO organization (id, slug, display_name) VALUES (CAST(:o AS uuid), :s, 'x')",
            s=f"log5-{org[:8]}")
        pid = one("INSERT INTO pm_projects (id, name, status, source, created_by, owns_statuses,"
                  " organization_id) VALUES (gen_random_uuid(), 'P', 'active', 'manual', 'x', true,"
                  " CAST(:o AS uuid))")
        one("INSERT INTO pm_task_statuses (project_id, name, category, organization_id)"
            " VALUES (CAST(:p AS uuid), 'S', 'todo', CAST(:o AS uuid))", p=pid)
        one("INSERT INTO pm_tags (organization_id, name, created_by)"
            " VALUES (CAST(:o AS uuid), 'wide', 'x')")
        one("INSERT INTO pm_recurrences (organization_id, project_id, freq, created_by)"
            " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), 'daily', 'x')", p=pid)
    _sql(live, "DELETE FROM organization WHERE id = CAST(:o AS uuid)", o=org)
    with live.admin.begin() as c:
        assert c.execute(text("SELECT count(*) FROM pm_change_log WHERE organization_id ="
                              " CAST(:o AS uuid)"), {"o": org}).scalar_one() == 0
