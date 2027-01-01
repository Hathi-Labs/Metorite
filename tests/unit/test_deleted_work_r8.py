"""WS-39 LOG-6 (task 7218) — an admin looks up deleted work (R8).

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.9 and the LOG-6 line
of §3.8a.12. Code: ``gateway/routes/projects/change_log.py`` and the chat tool
``skill_projects.inbox.find_deleted_work``. The database half needs
``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass. The real gateway app
answers, as a NON-privileged role, and the real triggers write each row.

**The criteria**, each with the change that turns it red (R7):

1. An admin finds a deleted shared task and its deleter, by name, number, person
   and time, and reads it as it was. M1: read the newest row, not the `delete` row.
2. A member gets 403, also one with only one of the two rights. M2: ``any``.
3. A private task, a task of another organization, a live task and an unknown id
   give the same 404. M3: drop ``NOT is_private`` and set ``app.change_log_all``.
4. An agent and a dispatched run get 404. M4: drop the agent test.
5. With the flag off, both routes answer 404. M5: drop the flag test.
6. The pages neither repeat nor skip rows of one moment. M6: page by time alone.
7. No id, stamp or login leaves, and the cursor holds no ``seq``. M7: send ``before``.
"""
from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_auth import agent_oauth
from acb_auth.access import invalidate
from acb_common import get_settings
from fastapi import HTTPException
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_mcp_edge_assignees as t
from tests.unit import test_pm_change_log_privacy_r8 as log4
from tests.unit import test_pm_change_log_r8 as log3
from tests.unit.test_mcp_edge_assignees import world  # noqa: F401  (a fixture)

live_app, live, redis_fake = log3.live_app, log3.live, log3.redis_fake
_mine, _request, MEMBER = log3._mine, log3._request, log3.MEMBER
_personal = log4._personal

_ROOT = Path(__file__).resolve().parents[2]
_DB = log3.w._DB_GATE
RIGHTS = ("admin:access:manage", "data:org:read")
PAIRS = (("GET", "/projects/deleted"), ("GET", "/projects/deleted/{kind}/{item_id}"))


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setattr(get_settings(), "projects_deleted_lookup_orgs", "*", raising=False)


def _c():
    from gateway.routes.projects import change_log

    return change_log


# ── With no database ────────────────────────────────────────────────────────


@pytest.mark.parametrize(("value", "org", "on"), [
    ("", "11111111-2222-4333-8444-555555555555", False),
    ("*", "11111111-2222-4333-8444-555555555555", True),
    ("11111111-2222-4333-8444-555555555555", "11111111-2222-4333-8444-555555555555", True),
    ("aaaaaaaa-2222-4333-8444-555555555555", "11111111-2222-4333-8444-555555555555", False),
    ("*", None, False),
])
def test_5_the_flag_is_off_by_default_and_reads_a_list(monkeypatch, value, org, on) -> None:
    from acb_common.env_guard import is_platform_env
    from acb_common.settings import Settings
    from gateway.flag_reload import reloadable

    name = "PROJECTS_DELETED_LOOKUP_ORGS"
    assert Settings.model_fields["projects_deleted_lookup_orgs"].default == ""
    assert is_platform_env(name) and reloadable(name)
    env = (_ROOT / ".env.example").read_text(encoding="utf-8")
    assert re.search(rf"^{name}=$", env, re.MULTILINE)
    monkeypatch.setattr(get_settings(), "projects_deleted_lookup_orgs", value, raising=False)
    assert _c().lookup_allowed(org) is on


def test_4_the_routes_are_on_no_agent_list() -> None:
    from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES

    assert not set(PAIRS) & (set(agent_oauth.MCP_ROUTES) | set(RUN_ALLOWED_ROUTES))


@pytest.mark.parametrize(("who", "rights", "status"), [
    ({}, RIGHTS, None),
    ({}, RIGHTS[:1], 403), ({}, RIGHTS[1:], 403), ({}, (), 403),
    ({"agent": object()}, RIGHTS, 404), ({"run_agent": "coder"}, RIGHTS, 404),
    ({"organization_id": None}, RIGHTS, 404),
])
async def test_2_and_4_who_may_open_the_lookup(who, rights, status) -> None:
    user = SimpleNamespace(**{"organization_id": str(uuid.uuid4()), "agent": None,
                              "run_agent": None, **who},
                           has_permission=lambda right: right in rights)
    if status is None:
        assert await _c().require_lookup(user) is None
        return
    with pytest.raises(HTTPException) as refused:
        await _c().require_lookup(user)
    assert refused.value.status_code == status


@pytest.mark.parametrize(("entity", "action", "after", "said"), [
    ("guidance", "create", {"state": "active"}, "Saved a rule for agents"),
    ("guidance", "create", {"state": "retired"}, "Retired a rule for agents"),
    ("policy", "create", {"value": "ask"}, "Saved a policy for agents"),
    ("policy", "create", {}, "Saved a policy for agents"),
    ("authority", "create", {"state": "active"}, "Added a pinned Knowledge page"),
    ("authority", "change", {"state": "removed"}, "Removed a pinned Knowledge page"),
    ("tag", "delete", None, "Removed the tag Steel"),
    ("status", "change", {"name": "x"}, "Changed the status Steel"),
    ("grant", "delete", None, "Stopped sharing the project with ann"),
])
def test_1_the_words_of_a_part_say_what_happened(entity, action, after, said) -> None:
    """The rows of LOG-5, as plain rows. Mutation: read `create` as "added"."""
    row = SimpleNamespace(entity=entity, action=action, before=None, after=after,
                          entity_key="ann@x.test", labels={"title": "Steel"})
    assert _c()._sentence(row, "project", {}) == said


@pytest.mark.parametrize(("field", "value", "said"), [
    ("importance", 3, "Yes"), ("importance", 0, "No"), ("importance", None, None),
    ("leveraged", False, "No"), ("estimate_mins", 30, "30 minutes"), ("tags", ["a", "b"], "a, b"),
    ("status_id", "x", "not known"),
])
def test_1_a_value_reads_as_a_person_reads_it(field, value, said) -> None:
    """Mutation: send the stored number of `importance`."""
    assert _c()._said("task", field, value, {}, {}) == said


@pytest.mark.parametrize(("old", "new", "said"), [(3, 2, []), (2, 0, [("Yes", "No")])])
def test_1_a_change_that_a_person_cannot_see_has_no_values(old, new, said) -> None:
    """Mutation: show a change of the stored number as "Yes" to "Yes"."""
    row = SimpleNamespace(entity="task", action="change",
                          before={"importance": old}, after={"importance": new})
    assert [(c["old"], c["new"]) for c in _c()._changes(row, "task", {}, {})] == said


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_deleted_work_r8.py" in r8_lists.must_run()


async def test_the_chat_tool_says_what_it_may_not_show_and_reads_the_rest(monkeypatch) -> None:
    import skill_projects
    from skill_projects import inbox

    from tests.unit._projects_agent_fakes import FakeResponse, fake_gateway, writes

    one = str(uuid.uuid4())
    answer: Any = None
    calls = fake_gateway(monkeypatch, lambda call: answer)
    find = skill_projects.find_deleted_work
    for status, detail, said in (
            (404, _c().LOOKUP_OFF, inbox.DELETED_OFF), (404, _c().NOT_FOUND, inbox.DELETED_NOT_FOUND),
            (403, _c().ADMIN_ONLY, inbox.DELETED_ADMIN_ONLY)):
        answer = FakeResponse({"detail": detail}, status_code=status)
        assert await find(kind="task", item_id=one) == said
    sent = len(calls)
    assert "project or task" in await find(kind="page")
    assert "Pass kind" in await find(item_id=one)
    assert len(calls) == sent, "a bad input reaches no route"

    row = {"kind": "task", "id": one, "name": "Steel order", "ref": "#12",
           "project_name": "Yard", "deleted_at": "2026-12-30T09:00:00+00:00",
           "deleted_by": {"address": "gone@x.test", "name": None}, "on_behalf_of": None,
           "channel": "direct", "deleted_with": "Yard"}
    answer = {"rows": [row], "next": "abc"}
    out = await find("steel", kind="task")
    assert inbox.data("Steel order") in out and inbox.data("Yard") in out and one in out
    assert "gone@x.test" not in out and inbox.data("gone") in out
    assert "directly in the database" in out and "went with its project" in out
    assert "before=abc" in out
    answer = {**row, "next": None, "fields": [{"label": "Status", "value": "To do"}], "changes": [
        {"at": "2026-12-29T09:00:00+00:00", "by": None, "on_behalf_of": None, "channel": "app",
         "text": "Renamed the task",
         "changes": [{"label": "Title", "old": "Steel", "new": "Steel order"}]}]}
    out = await find(kind="task", item_id=one)
    assert f"Status: {inbox.data('To do')}" in out and inbox.data("Renamed the task") in out
    assert f"Title: {inbox.data('Steel')} → {inbox.data('Steel order')}" in out
    assert writes(calls) == [] and inbox.HISTORY_PAGE_MAX == _c().MAX_PAGE


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.fixture
def admin(live):
    """MEMBER holds the two rights of an admin."""
    role = "mcpw-" + MEMBER.split("@")[0]
    for right in RIGHTS:
        live.seeder.one(
            "INSERT INTO org_role_permission (role_id, permission) SELECT id, :p FROM org_role"
            " WHERE organization_id = CAST(:o AS uuid) AND slug = :s"
            " ON CONFLICT DO NOTHING RETURNING role_id", o=live.org, s=role, p=right)
    invalidate(MEMBER)
    yield live
    with live.admin.begin() as c:
        c.execute(text("DELETE FROM org_role_permission WHERE permission = ANY(:p) AND role_id IN"
                       " (SELECT id FROM org_role WHERE slug = :s)"), {"p": list(RIGHTS), "s": role})
    invalidate(MEMBER)


async def _delete(live, *tasks: str) -> None:
    """MEMBER made them, so MEMBER may delete them."""
    _sql(live, "UPDATE pm_tasks SET created_by = :m WHERE id = ANY(CAST(:t AS uuid[]))",
         m=MEMBER, t=list(tasks))
    for each in tasks:
        await _request(live, "DELETE", f"/projects/tasks/{each}")


async def _ask(live, path: str) -> Any:
    return await t._send(live, "GET", f"/projects/deleted{path}", body=None, signed=None, headers={})


async def _list(live, **query: Any) -> dict[str, Any]:
    from urllib.parse import urlencode

    r = await _ask(live, "?" + urlencode(query))
    assert r.status_code == 200, r.text
    return r.json()


def _sql(live, sql: str, **params: Any) -> None:
    with live.admin.begin() as c:
        c.execute(text(sql), params)


@_DB
async def test_1_an_admin_finds_a_deleted_task_and_reads_it_as_it_was(admin) -> None:
    live = admin
    word = uuid.uuid4().hex[:8]
    pid = _mine(live, f"Yard {word}")
    todo, later = live.seeder.status(pid, "To do", "todo", 0), live.seeder.status(
        pid, "Later", "todo", 1)
    task = live.seeder.task(pid, todo, f"Steel_{word}")
    decoy = live.seeder.task(pid, todo, f"SteelX{word}")
    _sql(live, "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, organization_id)"
               " VALUES (CAST(:t AS uuid), 'log6-ann@x.test', 'x', CAST(:o AS uuid))",
         t=task, o=live.org)
    await _request(live, "PATCH", f"/projects/tasks/{task}",
                   {"title": f"Steel_{word} order", "status_id": later})
    start = datetime.now(UTC)
    await _delete(live, decoy, task)

    got = await _list(live, q=f"steel_{word}")
    assert [r["id"] for r in got["rows"]] == [task], "`_` is a letter here, not a wildcard"
    [row] = got["rows"]
    assert set(row) == {"kind", "id", "name", "ref", "project_name", "deleted_at", "deleted_by",
                        "on_behalf_of", "channel", "deleted_with"}
    assert (row["kind"], row["name"], row["project_name"]) == (
        "task", f"Steel_{word} order", f"Yard {word}")
    assert row["deleted_by"]["address"] == MEMBER and row["channel"] == "app"
    assert (row["on_behalf_of"], row["deleted_with"]) == (None, None)

    ref = row["ref"]
    for q in (ref, ref.removeprefix("#")):
        assert task in [r["id"] for r in (await _list(live, q=q, kind="task"))["rows"]]
    since = start.isoformat()
    ids = [r["id"] for r in (await _list(live, by=MEMBER.upper(), since=since))["rows"]]
    assert ids == [task, decoy], "newest first"
    assert (await _list(live, by="nobody@x.test"))["rows"] == []
    assert (await _list(live, q=word, until=since))["rows"] == []
    assert (await _list(live, q=word, kind="project"))["rows"] == []

    r = await _ask(live, f"/task/{task}")
    one = r.json()
    assert {k: one[k] for k in row} == row
    fields = {f["label"]: f["value"] for f in one["fields"]}
    assert (fields["Title"], fields["Status"], fields["Project"], fields["Assignees"]) == (
        f"Steel_{word} order", "Later", f"Yard {word}", "log6-ann")
    assert [c["text"] for c in one["changes"]] == [
        "Deleted the task", "Changed the creator", "Changed the status", "Renamed the task",
        "Gave the task to log6-ann", "Created the task"]
    assert [c["changes"] for c in one["changes"][2:4]] == [
        [{"label": "Status", "old": "To do", "new": "Later"}],
        [{"label": "Title", "old": f"Steel_{word}", "new": f"Steel_{word} order"}]]
    # Criterion 7. No id of another row, and nothing of the database.
    for leak in (pid, todo, later, "db_role", "stamp", "tx_id", "seq", "organization_id", live.org):
        assert leak not in r.text, leak


@_DB
async def test_1_a_project_counts_its_tasks_and_a_task_names_its_project(admin) -> None:
    live = admin
    word = uuid.uuid4().hex[:8]
    pid = _mine(live, f"Dock {word}")
    todo = live.seeder.status(pid, "To do", "todo", 0)
    tasks = {live.seeder.task(pid, todo, f"{word} {n}") for n in range(3)}
    alone = live.seeder.task(pid, todo, f"{word} alone")
    await _delete(live, alone)
    _sql(live, "INSERT INTO pm_project_grants (project_id, subject, created_by, organization_id)"
               " VALUES (CAST(:p AS uuid), 'log6-bo@x.test', 'x', CAST(:o AS uuid))",
         p=pid, o=live.org)
    await _request(live, "PATCH", f"/projects/nodes/{pid}", {"name": f"Dock two {word}"})
    await _request(live, "DELETE", f"/projects/nodes/{pid}")
    rows = {r["id"]: r for r in (await _list(live, q=word))["rows"]}
    assert set(rows) == {pid, alone, *tasks}
    assert rows[pid]["tasks"] == 3 and "deleted_with" not in rows[pid]
    assert {rows[i]["deleted_with"] for i in tasks} == {f"Dock two {word}"}
    assert rows[alone]["deleted_with"] is None
    one = (await _ask(live, f"/project/{pid}")).json()
    fields = {f["label"]: f["value"] for f in one["fields"]}
    assert fields["Name"] == f"Dock two {word}" and "log6-bo" in fields["Shared with"]
    said = [c["text"] for c in one["changes"]]
    assert said[0] == "Deleted the project" and "Renamed the project" in said
    assert "Shared the project with log6-bo" in said
    assert said.count("Deleted the project") == 1, "the rows of its tasks are not in its story"


@_DB
async def test_1_the_person_and_the_time_of_an_agent_delete(admin) -> None:
    """A delete by an agent for a person shows for that person, in any case of the
    letters. `since` is in the range, and `until` is not. Mutations: read the actor
    only, compare the letters as stored, `>` for `>=`, `<=` for `<`."""
    live, one = admin, str(uuid.uuid4())
    sam, at = f"Log6-{uuid.uuid4().hex[:8]}@X.test", "2026-12-02T10:00:00+00:00"
    _sql(live, "INSERT INTO pm_change_log (organization_id, entity, entity_id, task_id, action,"
               " at, actor, on_behalf_of, channel, before, labels, is_private) VALUES"
               " (CAST(:o AS uuid), 'task', CAST(:t AS uuid), CAST(:t AS uuid), 'delete',"
               " CAST(:at AS timestamptz), 'agent:Coder', :sam, 'agent', '{}',"
               " jsonb_build_object('title', 'By an agent'), false)",
         o=live.org, t=one, at=datetime.fromisoformat(at), sam=sam)
    for by in (sam.lower(), sam.upper()):
        [row] = (await _list(live, by=by))["rows"]
        assert row["id"] == one and row["on_behalf_of"]["address"].lower() == sam.lower()
        assert row["deleted_by"]["address"].lower() == "agent:coder"
    later = "2026-12-02T10:00:01+00:00"
    assert [r["id"] for r in (await _list(live, by=sam, since=at, until=later))["rows"]] == [one]
    assert (await _list(live, by=sam, since=later))["rows"] == []
    assert (await _list(live, by=sam, until=at))["rows"] == []


@_DB
async def test_1_the_story_of_a_task_has_its_links_on_both_sides(admin) -> None:
    """The rows of LOG-5, from the real triggers. A link with a private task stays out.
    Mutation: read the rows of the source of a link only."""
    live, word = admin, uuid.uuid4().hex[:8]
    pid = _mine(live, f"Links {word}")
    todo = live.seeder.status(pid, "To do", "todo", 0)
    task, one, two = (live.seeder.task(pid, todo, f"{word} {n}") for n in range(3))
    home, lane = _personal(live, f"Own {word}", f"log6-{word}@mcpwrites.test")
    secret = live.seeder.task(home, lane, f"Secret {word}")
    for source, target in ((task, one), (two, task), (task, secret), (secret, task)):
        _sql(live, "INSERT INTO pm_task_links (organization_id, source_task_id, target_task_id,"
                   " link_type, created_by) VALUES (CAST(:o AS uuid), CAST(:s AS uuid),"
                   " CAST(:t AS uuid), 'blocks', 'x')", o=live.org, s=source, t=target)
    await _delete(live, task)
    r = await _ask(live, f"/task/{task}")
    said = [c["text"] for c in r.json()["changes"]]
    assert said.count("Added a link to another task") == 2, said
    for leak in (secret, home, "Secret"):
        assert leak not in r.text, leak


@_DB
async def test_2_a_member_gets_403_in_words(live) -> None:
    invalidate(MEMBER)
    for path in ("", f"/task/{uuid.uuid4()}"):
        r = await _ask(live, path)
        assert (r.status_code, r.json()["detail"]) == (403, _c().ADMIN_ONLY)


@_DB
async def test_3_each_item_that_may_not_show_gives_the_same_404(admin) -> None:
    live = admin
    word = uuid.uuid4().hex[:8]
    home, lane = _personal(live, f"Own {word}", f"log6-{word}@mcpwrites.test")
    secret = live.seeder.task(home, lane, f"Secret {word}")
    _sql(live, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=secret)
    pid = _mine(live, f"Open {word}")
    alive = live.seeder.task(pid, live.seeder.status(pid, "To do", "todo", 0), f"Alive {word}")
    other_org, foreign = str(uuid.uuid4()), str(uuid.uuid4())
    _sql(live, "INSERT INTO organization (id, slug, display_name) VALUES (CAST(:o AS uuid), :s, :s)",
         o=other_org, s=f"log6-{word}")
    _sql(live, "INSERT INTO pm_change_log (organization_id, entity, entity_id, task_id, action,"
               " channel, before, labels, is_private) VALUES (CAST(:o AS uuid), 'task',"
               " CAST(:t AS uuid), CAST(:t AS uuid), 'delete', 'app', '{}',"
               " jsonb_build_object('title', CAST(:n AS text)), false)",
         o=other_org, t=foreign, n=f"Foreign {word}")
    _sql(live, "DELETE FROM pm_projects WHERE id = CAST(:p AS uuid)", p=home)
    assert (await _list(live, q=word))["rows"] == []
    answers = [await _ask(live, f"/{path}") for path in (
        f"task/{uuid.uuid4()}", f"task/{secret}", f"task/{foreign}", f"task/{alive}",
        f"project/{home}", f"project/{secret}", "task/not-an-id")]
    assert {(r.status_code, r.text) for r in answers} == {(404, answers[0].text)}
    assert answers[0].json()["detail"] == _c().NOT_FOUND
    assert (await _ask(live, f"/page/{alive}")).status_code == 422


@_DB
async def test_3_the_private_time_of_a_task_stays_out_of_its_story(admin) -> None:
    """The task was private, then the team got it. Its story starts at that moment."""
    live = admin
    word = uuid.uuid4().hex[:8]
    home, lane = _personal(live, f"Hidden {word}", f"log6-{word}@mcpwrites.test")
    task = live.seeder.task(home, lane, f"Draft {word}")
    _sql(live, "UPDATE pm_tasks SET title = :n WHERE id = CAST(:t AS uuid)",
         n=f"Private words {word}", t=task)
    pid = _mine(live, f"Team {word}")
    todo = live.seeder.status(pid, "To do", "todo", 0)
    _sql(live, "UPDATE pm_tasks SET project_id = CAST(:p AS uuid), root_project_id ="
               " (SELECT root_project_id FROM pm_tasks WHERE id = CAST(:x AS uuid)),"
               " status_id = CAST(:s AS uuid), title = :n WHERE id = CAST(:t AS uuid)",
         p=pid, x=live.seeder.task(pid, todo, "Other"), s=todo, n=f"Shared {word}", t=task)
    await _delete(live, task)
    r = await _ask(live, f"/task/{task}")
    assert [c["text"] for c in r.json()["changes"]] == [
        "Deleted the task", "Changed the creator", "Moved the task from private work to the team"]
    for leak in ("Private words", "Draft", "Hidden", home):
        assert leak not in r.text, leak


@_DB
async def test_5_with_the_flag_off_both_routes_are_404(admin, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "projects_deleted_lookup_orgs", "", raising=False)
    for path in ("", f"/task/{uuid.uuid4()}"):
        r = await _ask(admin, path)
        assert (r.status_code, r.json()["detail"]) == (404, _c().LOOKUP_OFF)


@_DB
async def test_5_the_tree_tells_the_app_that_the_lookup_is_on(live, monkeypatch) -> None:
    """LOG-7. Each member gets the key, and the route says who may read. A dark org
    gets no key, so the section does not draw. Mutation: send the key always."""
    async def tree() -> dict[str, Any]:
        r = await t._send(live, "GET", "/projects/tree", body=None, signed=None, headers={})
        assert r.status_code == 200, r.text
        return r.json()

    assert (await tree())["deleted_lookup"] is True
    monkeypatch.setattr(get_settings(), "projects_deleted_lookup_orgs", "", raising=False)
    assert "deleted_lookup" not in await tree()


@_DB
async def test_6_the_pages_neither_repeat_nor_skip_rows_of_one_moment(admin) -> None:
    live = admin
    word, one = uuid.uuid4().hex[:8], str(uuid.uuid4())
    with live.admin.begin() as c:
        for n in range(23):
            c.execute(text(
                "INSERT INTO pm_change_log (organization_id, entity, entity_id, task_id, action,"
                " at, channel, before, labels, is_private) VALUES (CAST(:o AS uuid), 'task',"
                " gen_random_uuid(), CAST(:t AS uuid), 'delete', CAST(:at AS timestamptz), 'app',"
                " '{}', jsonb_build_object('title', CAST(:n AS text)), false)"),
                {"o": live.org, "t": one, "n": f"{word} {n}",
                 "at": datetime(2026, 12, 1, tzinfo=UTC) + timedelta(seconds=n // 9)})
    seen: list[str] = []
    query: dict[str, Any] = {"q": word, "limit": 4}
    for _ in range(12):
        page = await _list(live, **query)
        seen += [r["name"] for r in page["rows"]]
        if page["next"] is None:
            break
        at, sent = json.loads(base64.urlsafe_b64decode(page["next"] + "=="))
        assert datetime.fromisoformat(at) and 0 < sent <= 9, "a time and a count, and no seq"
        query["before"] = page["next"]
    assert seen == [f"{word} {n}" for n in reversed(range(23))]

    def cursor(*parts: Any) -> str:
        return base64.urlsafe_b64encode(json.dumps(parts).encode()).decode().rstrip("=")

    for bad in ("nope", "%00", "W10", cursor("x", 1), cursor("2026-12-01T00:00:00", 1),
                cursor("2026-12-01T00:00:00+00:00", 0), cursor("0001-01-01T00:00:00+14:00", 1)):
        assert (await _ask(live, f"?before={bad}")).status_code == 422, bad
    for bad in ("limit=101", "limit=0", "kind=page", "since=soon",
                "since=0001-01-01T00:00:00%2B14:00"):
        assert (await _ask(live, f"?{bad}")).status_code == 422, bad
    assert (await _ask(live, f"?q=%00{word}&by=%00&since=2026-12-01")).status_code == 200
