"""R8 — a project and its GitHub repository (WS-SF SF-7a, task 4380).

Spec: ``project-docs/specs/software_factory.md`` §4.2.1. The world is the one of
``test_github_issues_r8.py``: a real Postgres as the NON-privileged role, two
organizations, the real routers, signed webhooks and a fake GitHub on
``httpx.MockTransport``. No test calls GitHub.

The eight "Done when" facts of §4.2.1, and the tests that prove each:

1. ``test_c1_*``: one repo to one project and one project to one repo, also with
   two writers at once.
2. ``test_c2_*``: another org cannot read or write the link, and the project of
   another org is refused.
3. ``test_c3_*``: the write needs ``integrations:manage`` and a project that the
   member can open, and that can take a task.
4. ``test_c4_*``: a member who cannot open the project gets 404, and no answer
   names the project.
5. ``test_c5_*``: an unlink keeps each task and the intake project. A delete of
   the linked project clears the link and keeps the other tasks.
6. ``test_c6_*``: the filter returns only the tasks of the linked repo.
7. ``test_c7_*``: the default read.
8. ``test_c8_*``: with the flag off, each new route and the filter answer 404.

R7, the mutations. Each one was run by hand on 2026-11-30, turned the named
test red, and was undone with git.

* M1 the writes lose ``integrations:manage`` ->
  ``test_c3_a_write_needs_manage_and_a_read_does_not``.
* M2 ``open_project`` loads with no visibility ->
  ``test_c4_a_member_who_cannot_open_the_project_gets_404[hidden]``.
* M3 ``require_repo_link_on`` loses the flag ->
  ``test_c8_with_the_flag_off_each_route_is_404`` (the master off).
* M4 ``_LINK_SQL`` loses its ``WHERE`` ->
  ``test_c1_a_second_link_is_409_and_names_nothing[same_repo]``.
* M5 the unique violation is not mapped to 409 ->
  ``test_c1_a_second_link_is_409_and_names_nothing[same_project]``.
* M6 ``ProjectRepoIn.pick`` accepts an unlisted repo ->
  ``test_c1_the_repo_must_be_listed_and_no_session_waits_on_github``.
* M7 the list names each linked project ->
  ``test_c4_no_answer_names_a_hidden_linked_project``.
* M8 ``ISSUE_FILTER_SQL`` loses the link predicate ->
  ``test_c6_a_project_with_no_link_gives_an_empty_list``.
* M9 ``ISSUE_FILTER_SQL`` loses the installation predicate -> the same test.
* M10 the default read skips ``intake_refusal`` ->
  ``test_c7_no_default_when_the_project_cannot_take_a_task[archived]``.
* M11 ``check_issue_filter`` loses the flag ->
  ``test_c8_with_the_flag_off_each_route_is_404`` (the master off).
* M12 a row of another installation keeps its opt-in ->
  ``test_c1_a_row_of_an_old_installation_never_blocks``.
* M13 ``link_project`` keeps the old link of the project -> the same test.
* M14 a link does not set an empty intake ->
  ``test_c1_a_link_fills_an_empty_intake_of_a_stored_repo``.
* M15 ``_can_link`` refuses nothing ->
  ``test_c3_a_node_that_takes_no_link``.

The lock of the repo row (``stored_repo_for_write``) has no mutation of its
own. The upsert and the unique index hold the two races without it.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_github_repo_link_r8.py -q -rs
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common.db import tenant_session

from tests.unit import _github_r8 as g
from tests.unit._agent_board_r8 import project
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_github_issues_r8 import (  # noqa: F401
    _DB_GATE,
    ADMIN_A,
    ADMIN_A2,
    ADMIN_B,
    INSTALL_A,
    NAME_A,
    NAME_A2,
    NAME_B,
    REAL_CLIENT,
    REPO_A,
    REPO_A2,
    REPO_B,
    _exec,
    app_engine,
    issue,
    move_to,
    opt_in,
    promoted,
    put,
    seeded,
    send,
    stored,
    tasks_in,
)
from tests.unit.test_github_issues_r8 import world as _issues_world  # noqa: F401

pytestmark = _DB_GATE

#: An installation that the org had before.
OLD_INSTALL = 7999
TAKEN = "That repository or that project has a link already. Unlink it first."
SECRET_NAME = "Quarry Plan"


@pytest.fixture
def world(_issues_world, monkeypatch):  # noqa: F811
    """The world of the issues suite. The link routes count their sessions too,
    so a GitHub call inside one shows."""
    from gateway.routes.projects import github_repo

    w = _issues_world
    real = github_repo._tenant_session

    @asynccontextmanager
    async def counted(*args: Any, **kwargs: Any):
        w.opened["n"] += 1
        try:
            async with real(*args, **kwargs) as db:
                yield db
        finally:
            w.opened["n"] -= 1

    monkeypatch.setattr(github_repo, "_tenant_session", counted)
    _exec(w.p, "UPDATE pm_projects SET name = :n WHERE id = CAST(:proj AS uuid)",
          n=SECRET_NAME, proj=w.s.hidden["id"])
    return w


# ── The callers ─────────────────────────────────────────────────────────────


def who(w: Any, email: str = ADMIN_A, org: str | None = None, *,
        manage: bool = True) -> UserContext:
    perms = ["feature:projects", "feature:integrations"]
    if manage:
        perms.append("integrations:manage")
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(perms), organization_id=org or w.p.org_a)


async def _request(
    caller: UserContext, method: str, path: str, body: Any = None,
    params: dict | None = None,
) -> httpx.Response:
    """One request through the real Projects router, inside the caller's engine
    scope. The override binds the tenant from the user, as auth does."""
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import projects

    async def _caller() -> Any:
        bind_tenant(caller.organization_id)
        return caller

    app = FastAPI()
    app.include_router(projects.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with REAL_CLIENT(transport=httpx.ASGITransport(app=app),
                               base_url="http://gateway.test") as client:
            return await client.request(method, path, json=body, params=params)
    finally:
        release_tenant(scope)


def request(w: Any, caller: UserContext, method: str, path: str, body: Any = None,
            params: dict | None = None) -> httpx.Response:
    async def go() -> httpx.Response:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            return await _request(caller, method, path, body, params)

    return asyncio.run(go())


def path_of(project_id: str) -> str:
    return f"/projects/nodes/{project_id}/github-repo"


def read(w: Any, project_id: str, caller: UserContext | None = None) -> httpx.Response:
    return request(w, caller or who(w), "GET", path_of(project_id))


def link(w: Any, project_id: str, repo: int = REPO_A,
         caller: UserContext | None = None) -> httpx.Response:
    return request(w, caller or who(w), "PUT", path_of(project_id), {"repo_id": repo})


def unlink(w: Any, project_id: str, caller: UserContext | None = None) -> httpx.Response:
    return request(w, caller or who(w), "DELETE", path_of(project_id))


def listed(w: Any, caller: UserContext | None = None) -> httpx.Response:
    from gateway.routes.github import connect

    return asyncio.run(g.call(w.p, caller or who(w), [connect.router], "GET",
                              "/integrations/github/app/repos", real_client=REAL_CLIENT))


def repo_of(resp: httpx.Response, repo: int = REPO_A) -> dict[str, Any]:
    (found,) = [r for r in resp.json()["repositories"] if r["repo_id"] == repo]
    return found


def links(w: Any) -> dict[tuple[str, int], str]:
    """Every link of every org, read as the superuser."""
    found = g.rows(w.p, "SELECT organization_id, repo_id, linked_project_id "
                        "FROM pm_github_repos WHERE linked_project_id IS NOT NULL")
    return {(str(r.organization_id), int(r.repo_id)): str(r.linked_project_id)
            for r in found}


def a_link(w: Any, project_id: str, repo: int = REPO_A) -> dict[tuple[str, int], str]:
    return {(w.p.org_a, repo): project_id}


def default_for(w: Any, task_id: Any, org: str | None = None) -> str | None:
    from gateway import github_issues

    org = org or w.p.org_a

    async def go() -> str | None:
        async with tenant_engine_scope(g.app_dsn(w.p)), tenant_session(org) as db:
            return await github_issues.default_project_for_task(db, org, str(task_id))

    return asyncio.run(go())


def filtered(w: Any, project_id: str | None, caller: UserContext | None = None,
             **params: str) -> httpx.Response:
    query = {"from_issues": "true", **params}
    if project_id is not None:
        query["project_id"] = project_id
    return request(w, caller or who(w), "GET", "/projects/tasks", params=query)


def ids(resp: httpx.Response) -> set[str]:
    assert resp.status_code == 200, resp.text
    body = resp.json()
    found = {row["id"] for row in body["rows"]}
    assert body["total"] == len(found), body
    return found


def ref_of(task: Any) -> str:
    return str(task.id)


# ── 1. One repo and one project ─────────────────────────────────────────────


def test_c1_a_link_reads_back_and_never_turns_issues_on(world) -> None:
    w = world
    resp = link(w, w.s.queue["id"])
    assert resp.status_code == 200, resp.text
    expected = {"project_id": w.s.queue["id"], "connected": True, "repository": {
        "repo_id": REPO_A, "full_name": NAME_A, "issues_enabled": False}}
    assert resp.json() == expected
    assert read(w, w.s.queue["id"]).json() == expected
    row = stored(w)
    assert (row.issues_enabled, row.enabled_at, row.enabled_by) == (False, None, None)
    assert str(row.intake_project_id) == w.s.queue["id"], "a repo with no intake takes it"
    assert links(w) == a_link(w, w.s.queue["id"])
    send(w, "opened", issue(created="2027-01-01T00:00:00Z"))
    assert tasks_in(w, w.s.queue["id"]) == []
    assert [(a[0], a[2]["action"], a[2]["repo_id"], a[2]["project_id"]) for a in w.audits] == [
        (w.p.org_a, "github.repo.linked", REPO_A, w.s.queue["id"])]


def test_c1_a_link_keeps_the_intake_and_the_opt_in(world) -> None:
    w = world
    opt_in(w)
    before = stored(w)
    resp = link(w, w.s.queue["id"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["repository"]["issues_enabled"] is True
    after = stored(w)
    assert str(after.intake_project_id) == w.s.team["id"]
    assert (after.issues_enabled, after.enabled_at, after.enabled_by) == (
        True, before.enabled_at, before.enabled_by)


def test_c1_a_link_fills_an_empty_intake_of_a_stored_repo(world) -> None:
    w = world
    opt_in(w, enabled=False, intake=None)
    assert link(w, w.s.queue["id"]).status_code == 200
    row = stored(w)
    assert (str(row.intake_project_id), row.issues_enabled) == (w.s.queue["id"], False)


def test_c1_a_link_never_picks_the_intake_of_a_repo_with_issues_on(world) -> None:
    """The intake project was deleted and the issues stay on. A link must not
    steer the next issue, so only the opt-in picks the intake."""
    w = world
    opt_in(w, intake=None)
    assert link(w, w.s.queue["id"]).status_code == 200
    row = stored(w)
    assert (row.intake_project_id, str(row.linked_project_id), row.issues_enabled) == (
        None, w.s.queue["id"], True)
    send(w, "opened", issue())
    assert tasks_in(w, w.s.queue["id"]) == [] and tasks_in(w) == []


def test_c1_the_same_link_again_is_ok(world) -> None:
    w = world
    assert link(w, w.s.queue["id"]).status_code == 200
    assert link(w, w.s.queue["id"]).status_code == 200
    assert links(w) == a_link(w, w.s.queue["id"])


@pytest.mark.parametrize("second", ["same_repo", "same_project"])
def test_c1_a_second_link_is_409_and_names_nothing(world, second) -> None:
    w = world
    assert link(w, w.s.queue["id"], REPO_A).status_code == 200
    if second == "same_repo":
        resp = link(w, w.s.team["id"], REPO_A)
    else:
        resp = link(w, w.s.queue["id"], REPO_A2)
    assert resp.status_code == 409, resp.text
    assert resp.json() == {"detail": TAKEN}
    assert links(w) == a_link(w, w.s.queue["id"])
    assert len(w.audits) == 1


@pytest.mark.parametrize("second", ["same_repo", "same_project"])
def test_c1_two_writers_at_once_make_one_link(world, second) -> None:
    """The first writer holds its transaction open. The route of the second one
    waits for it, and then answers 409."""
    from gateway import github_issues

    w = world
    target, repo = ((w.s.team["id"], REPO_A) if second == "same_repo"
                    else (w.s.queue["id"], REPO_A2))

    async def go() -> tuple[bool, httpx.Response]:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            held, release = asyncio.Event(), asyncio.Event()

            async def first() -> None:
                async with tenant_session(w.p.org_a) as db:
                    row = await github_issues.link_project(
                        db, w.p.org_a, project_id=w.s.queue["id"], repo_id=REPO_A,
                        installation_id=INSTALL_A, full_name=NAME_A)
                    assert row is not None
                    held.set()
                    await release.wait()

            one = asyncio.create_task(first())
            await held.wait()
            two = asyncio.create_task(
                _request(who(w), "PUT", path_of(target), {"repo_id": repo}))
            await asyncio.sleep(1.5)
            waited = not two.done()
            release.set()
            await one
            return waited, await two

    waited, resp = asyncio.run(go())
    assert waited, "the second writer did not wait for the first one"
    assert resp.status_code == 409, resp.text
    assert resp.json() == {"detail": TAKEN}
    assert links(w) == a_link(w, w.s.queue["id"])


def test_c1_a_row_of_an_old_installation_never_blocks(world) -> None:
    w = world
    # The repo, and the project, each hold a link of an old installation.
    opt_in(w, install=OLD_INSTALL, linked=w.s.hidden["id"])
    opt_in(w, repo=REPO_A2, name=NAME_A2, install=OLD_INSTALL, linked=w.s.queue["id"])
    assert read(w, w.s.queue["id"]).json()["repository"] is None
    assert repo_of(listed(w))["linked"] is False
    resp = link(w, w.s.queue["id"], REPO_A)
    assert resp.status_code == 200, resp.text
    assert links(w) == a_link(w, w.s.queue["id"])
    row = stored(w)
    assert (row.installation_id, row.issues_enabled, row.enabled_at, row.enabled_by,
            row.cursor_at) == (INSTALL_A, False, None, None, None)
    assert str(row.intake_project_id) == w.s.team["id"]
    send(w, "opened", issue(created="2027-01-01T00:00:00Z"))
    assert tasks_in(w) == [], "a link must not turn the new installation on"


def test_c1_a_new_opt_in_drops_the_link_of_an_old_installation(world) -> None:
    w = world
    opt_in(w, install=OLD_INSTALL, linked=w.s.queue["id"])
    resp = put(w, {"issues_enabled": True, "intake_project_id": w.s.team["id"]})
    assert resp.status_code == 200, resp.text
    assert (resp.json()["linked"], resp.json()["linked_project_id"]) == (False, None)
    assert links(w) == {}


def test_c1_a_link_of_an_old_installation_is_no_intake(world) -> None:
    w = world
    opt_in(w, install=OLD_INSTALL, enabled=False, intake=None, linked=w.s.queue["id"])
    resp = put(w, {"issues_enabled": True})
    assert resp.status_code == 422, resp.text


def test_c1_the_repo_must_be_listed_and_no_session_waits_on_github(world) -> None:
    w = world
    for repo in (REPO_B, 5):
        resp = link(w, w.s.queue["id"], repo)
        assert resp.status_code == 404, resp.text
        assert resp.json()["detail"] == "Repository not found"
    assert links(w) == {} and w.audits == []
    assert "/installation/repositories" in w.gh.requests
    assert set(w.gh.open_at_call) == {0}, "a session was open during a GitHub call"
    g.clear_github(w.p)
    assert link(w, w.s.queue["id"]).status_code == 404
    assert read(w, w.s.queue["id"]).json() == {
        "project_id": w.s.queue["id"], "connected": False, "repository": None}


def test_c1_a_full_name_links_the_listed_repo_only(world) -> None:
    w = world
    for name in (NAME_B, "acme/nothing"):
        resp = request(w, who(w), "PUT", path_of(w.s.queue["id"]), {"full_name": name})
        assert resp.status_code == 404, resp.text
    assert links(w) == {}
    resp = request(w, who(w), "PUT", path_of(w.s.queue["id"]),
                   {"full_name": NAME_A.lower()})
    assert resp.status_code == 200, resp.text
    assert resp.json()["repository"]["full_name"] == NAME_A, "the name is GitHub's"
    assert links(w) == a_link(w, w.s.queue["id"])


def test_c1_the_body_names_the_repo_only(world) -> None:
    w = world
    for body in ({"repo_id": REPO_A, "organization_id": w.p.org_b}, {},
                 {"repo_id": True}, {"repo_id": "880001"}, {"repo_id": 0},
                 {"repo_id": REPO_A, "full_name": NAME_A}):
        resp = request(w, who(w), "PUT", path_of(w.s.queue["id"]), body)
        assert resp.status_code == 422, (body, resp.text)
    assert links(w) == {}


# ── 2. Two organizations ────────────────────────────────────────────────────


def test_c2_another_org_cannot_read_or_write_the_link(world) -> None:
    w = world
    assert link(w, w.s.queue["id"]).status_code == 200
    outsider = who(w, ADMIN_B, w.p.org_b)
    for resp in (read(w, w.s.queue["id"], outsider),
                 link(w, w.s.queue["id"], REPO_B, outsider),
                 unlink(w, w.s.queue["id"], outsider),
                 filtered(w, w.s.queue["id"], outsider)):
        assert resp.status_code == 404, resp.text
        assert NAME_A not in resp.text
    assert links(w) == a_link(w, w.s.queue["id"])


def test_c2_the_project_and_the_repo_of_another_org_are_refused(world) -> None:
    w = world
    resp = link(w, w.s.team_b["id"], REPO_A)
    assert resp.status_code == 404 and resp.json()["detail"] == "Project not found"
    resp = link(w, w.s.queue["id"], REPO_B)
    assert resp.status_code == 404 and resp.json()["detail"] == "Repository not found"
    assert links(w) == {}


def test_c2_each_org_links_its_own(world) -> None:
    w = world
    assert link(w, w.s.queue["id"]).status_code == 200
    resp = link(w, w.s.team_b["id"], REPO_B, who(w, ADMIN_B, w.p.org_b))
    assert resp.status_code == 200, resp.text
    assert resp.json()["repository"]["full_name"] == NAME_B
    assert links(w) == {(w.p.org_a, REPO_A): w.s.queue["id"],
                        (w.p.org_b, REPO_B): w.s.team_b["id"]}


# ── 3. Who writes, and onto what ────────────────────────────────────────────


def test_c3_a_write_needs_manage_and_a_read_does_not(world) -> None:
    w = world
    reader = who(w, manage=False)
    assert link(w, w.s.queue["id"], caller=reader).status_code == 403
    assert links(w) == {} and w.gh.requests == []
    assert link(w, w.s.queue["id"]).status_code == 200
    assert unlink(w, w.s.queue["id"], reader).status_code == 403
    assert links(w) == a_link(w, w.s.queue["id"])
    resp = read(w, w.s.queue["id"], reader)
    assert resp.status_code == 200
    assert resp.json()["repository"]["full_name"] == NAME_A


@pytest.mark.parametrize("case", ["space", "folder", "archived", "personal", "sealed"])
def test_c3_a_node_that_takes_no_link(world, case) -> None:
    w = world
    node = project(w.p, w.p.org_a, ADMIN_A, parent=w.s.space)["id"]
    sql = {"folder": "kind = 'folder'", "archived": "archived_at = now()",
           "personal": f"personal_owner = '{ADMIN_A}'", "sealed": "sealed_at = now()"}
    if case == "space":
        node = w.s.space["id"]
    else:
        _exec(w.p, f"UPDATE pm_projects SET {sql[case]} WHERE id = CAST(:proj AS uuid)",
              proj=node)
    resp = link(w, node)
    # A sealed project opens for nobody (D63).
    assert resp.status_code == (404 if case == "sealed" else 422), resp.text
    assert links(w) == {} and w.gh.requests == []


def test_c3_an_archived_project_can_be_unlinked(world) -> None:
    w = world
    assert link(w, w.s.queue["id"]).status_code == 200
    _exec(w.p, "UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:proj AS uuid)",
          proj=w.s.queue["id"])
    resp = unlink(w, w.s.queue["id"])
    assert resp.status_code == 200, resp.text
    assert links(w) == {}


# ── 4. A project that the member cannot open ────────────────────────────────


@pytest.mark.parametrize("target", ["hidden", "random", "bad"])
def test_c4_a_member_who_cannot_open_the_project_gets_404(world, target) -> None:
    w = world
    assert link(w, w.s.hidden["id"], caller=who(w, ADMIN_A2)).status_code == 200
    node = {"hidden": w.s.hidden["id"], "random": str(uuid.uuid4()),
            "bad": "not-a-uuid"}[target]
    asked = len(w.gh.requests)
    for resp in (read(w, node), read(w, node, who(w, manage=False)),
                 link(w, node, REPO_A2), unlink(w, node)):
        assert resp.status_code == 404, resp.text
        assert resp.json() == {"detail": "Project not found"}
    assert links(w) == a_link(w, w.s.hidden["id"]) and len(w.gh.requests) == asked


def test_c4_no_answer_names_a_hidden_linked_project(world) -> None:
    w = world
    assert link(w, w.s.hidden["id"], caller=who(w, ADMIN_A2)).status_code == 200
    refused = link(w, w.s.queue["id"], REPO_A)
    assert refused.status_code == 409 and refused.json() == {"detail": TAKEN}
    resp = listed(w)
    found = repo_of(resp)
    assert (found["linked"], found["linked_project_id"], found["intake_project_id"]) == (
        True, None, None)
    assert w.s.hidden["id"] not in resp.text and SECRET_NAME not in resp.text
    assert w.s.hidden["id"] not in found["suggested_intake_project_ids"]
    other = repo_of(resp, REPO_A2)
    assert (other["linked"], other["linked_project_id"]) == (False, None)
    owner = repo_of(listed(w, who(w, ADMIN_A2)))
    assert (owner["linked"], owner["linked_project_id"]) == (True, w.s.hidden["id"])


def test_c4_the_list_names_an_archived_linked_project(world) -> None:
    w = world
    assert link(w, w.s.queue["id"]).status_code == 200
    _exec(w.p, "UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:proj AS uuid)",
          proj=w.s.queue["id"])
    found = repo_of(listed(w))
    assert (found["linked"], found["linked_project_id"]) == (True, w.s.queue["id"])
    assert w.s.queue["id"] not in found["suggested_intake_project_ids"]


# ── 5. Unlink and delete ────────────────────────────────────────────────────


def test_c5_an_unlink_keeps_the_tasks_and_the_intake(world) -> None:
    w = world
    opt_in(w, intake=w.s.queue["id"])
    assert link(w, w.s.queue["id"]).status_code == 200
    send(w, "opened", issue(1))
    (first,) = tasks_in(w, w.s.queue["id"])
    asked = len(w.gh.requests)
    resp = unlink(w, w.s.queue["id"])
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"project_id": w.s.queue["id"], "connected": True,
                           "repository": None}
    assert len(w.gh.requests) == asked, "an unlink calls no GitHub route"
    assert links(w) == {}
    row = stored(w)
    assert (str(row.intake_project_id), row.issues_enabled) == (w.s.queue["id"], True)
    send(w, "opened", issue(2))
    assert str(first.id) in {str(t.id) for t in tasks_in(w, w.s.queue["id"])}
    assert len(tasks_in(w, w.s.queue["id"])) == 2, "issues still arrive"
    assert default_for(w, first.id) is None
    assert [a[2]["action"] for a in w.audits] == [
        "github.repo.linked", "github.repo.unlinked"]
    assert unlink(w, w.s.queue["id"]).status_code == 200
    assert len(w.audits) == 2, "an unlink with no link records nothing"


def test_c5_an_unlink_clears_the_link_of_an_old_installation(world) -> None:
    w = world
    opt_in(w, install=OLD_INSTALL, linked=w.s.queue["id"])
    assert unlink(w, w.s.queue["id"]).status_code == 200
    assert links(w) == {} and w.gh.requests == []


def test_c5_a_delete_of_the_linked_project_clears_the_link(world) -> None:
    w = world
    gone = project(w.p, w.p.org_a, ADMIN_A, parent=w.s.space)["id"]
    opt_in(w)
    assert link(w, gone).status_code == 200
    send(w, "opened", issue(1))
    (kept,) = tasks_in(w)
    _exec(w.p, "DELETE FROM pm_projects WHERE id = CAST(:proj AS uuid)", proj=gone)
    assert links(w) == {}
    assert str(stored(w).intake_project_id) == w.s.team["id"]
    assert [str(t.id) for t in tasks_in(w)] == [str(kept.id)]
    assert default_for(w, kept.id) is None


# ── 6. The Issues filter ────────────────────────────────────────────────────


def _board(w: Any) -> tuple[set[str], Any, str]:
    """Two repos into `team`: two issues of REPO_A, one of REPO_A2 and one task
    with no issue. REPO_A links to `team`."""
    opt_in(w)
    opt_in(w, repo=REPO_A2, name=NAME_A2)
    assert link(w, w.s.team["id"]).status_code == 200
    send(w, "opened", issue(1, title="one"))
    send(w, "opened", issue(2, title="two"))
    send(w, "opened", issue(3, title="three"), repo=REPO_A2, name=NAME_A2)
    by_title = {t.title: t for t in tasks_in(w)}
    plain = str(uuid.uuid4())
    _exec(w.p, "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
               "task_number, status_id, title, created_by) VALUES (CAST(:id AS uuid), "
               "CAST(:o AS uuid), CAST(:proj AS uuid), CAST(:r AS uuid), 900001, "
               "CAST(:s AS uuid), 'plain', :e)",
          id=plain, o=w.p.org_a, proj=w.s.team["id"], r=w.s.team["root"],
          s=w.s.team["lanes"]["todo"], e=ADMIN_A)
    return {ref_of(by_title["one"]), ref_of(by_title["two"])}, by_title, plain


def test_c6_the_filter_keeps_the_tasks_of_the_linked_repo(world) -> None:
    w = world
    wanted, by_title, plain = _board(w)
    team = w.s.team["id"]
    assert ids(filtered(w, team, include_triage="true")) == wanted
    every = ids(request(w, who(w), "GET", "/projects/tasks",
                        params={"project_id": team, "include_triage": "true"}))
    assert every == wanted | {ref_of(by_title["three"]), plain}
    # The triage rule of the list stays.
    assert ids(filtered(w, team)) == set()
    move_to(w, by_title["one"].id, "todo")
    move_to(w, by_title["three"].id, "todo")
    assert ids(filtered(w, team)) == {ref_of(by_title["one"])}
    counts = filtered(w, team, with_status_counts="true").json()["status_counts"]
    assert counts == {w.s.team["lanes"]["todo"]: 1}
    # So does the archive rule.
    _exec(w.p, "UPDATE pm_tasks SET archived_at = now() WHERE id = :t", t=by_title["one"].id)
    assert ids(filtered(w, team)) == set()


def test_c6_the_filter_is_a_filter_of_one_project_list(world) -> None:
    w = world
    _wanted, by_title, _plain = _board(w)
    assert unlink(w, w.s.team["id"]).status_code == 200
    assert link(w, w.s.queue["id"]).status_code == 200
    queue = w.s.queue["id"]
    # The tasks sit in `team`, so the list of `queue` holds none of them.
    assert ids(filtered(w, queue, include_triage="true")) == set()
    _exec(w.p, "UPDATE pm_tasks SET project_id = CAST(:proj AS uuid) WHERE id = :t",
          proj=queue, t=by_title["two"].id)
    assert ids(filtered(w, queue, include_triage="true")) == {ref_of(by_title["two"])}


def test_c6_a_project_with_no_link_gives_an_empty_list(world) -> None:
    w = world
    _wanted, _by_title, _plain = _board(w)
    team = w.s.team["id"]
    assert unlink(w, team).status_code == 200
    resp = filtered(w, team, include_triage="true")
    assert ids(resp) == set() and resp.json()["total"] == 0
    # A link of an old installation is no link.
    assert link(w, team).status_code == 200
    assert len(ids(filtered(w, team, include_triage="true"))) == 2
    _exec(w.p, "UPDATE pm_github_repos SET installation_id = :i", i=OLD_INSTALL)
    assert ids(filtered(w, team, include_triage="true")) == set()
    g.clear_github(w.p)
    assert ids(filtered(w, team, include_triage="true")) == set()


def test_c6_the_filter_needs_a_project_that_the_member_can_open(world) -> None:
    w = world
    assert link(w, w.s.hidden["id"], caller=who(w, ADMIN_A2)).status_code == 200
    assert filtered(w, None).status_code == 422
    assert filtered(w, w.s.hidden["id"]).status_code == 404
    assert filtered(w, str(uuid.uuid4())).status_code == 404


# ── 7. The default read ─────────────────────────────────────────────────────


def test_c7_the_default_is_the_linked_project_of_an_issue_task(world) -> None:
    w = world
    _wanted, by_title, plain = _board(w)
    one = by_title["one"].id
    assert default_for(w, one) == w.s.team["id"]
    assert default_for(w, by_title["three"].id) is None, "its repo has no link"
    assert default_for(w, plain) is None, "it has no issue"
    assert default_for(w, uuid.uuid4()) is None
    assert default_for(w, one, w.p.org_b) is None
    assert unlink(w, w.s.team["id"]).status_code == 200
    assert link(w, w.s.queue["id"]).status_code == 200
    assert default_for(w, one) == w.s.queue["id"]


@pytest.mark.parametrize("case", ["archived", "sealed", "folder", "old_install", "off"])
def test_c7_no_default_when_the_project_cannot_take_a_task(
    world, monkeypatch, case,
) -> None:
    w = world
    _wanted, by_title, _plain = _board(w)
    one = by_title["one"].id
    assert unlink(w, w.s.team["id"]).status_code == 200
    node = project(w.p, w.p.org_a, ADMIN_A, parent=w.s.space)["id"]
    assert link(w, node).status_code == 200
    assert default_for(w, one) == node
    if case == "old_install":
        _exec(w.p, "UPDATE pm_github_repos SET installation_id = :i", i=OLD_INSTALL)
    elif case == "off":
        monkeypatch.setattr(w.settings, "github_app_orgs", "", raising=False)
    else:
        sql = {"archived": "archived_at = now()", "sealed": "sealed_at = now()",
               "folder": "kind = 'folder'"}[case]
        _exec(w.p, f"UPDATE pm_projects SET {sql} WHERE id = CAST(:proj AS uuid)",
              proj=node)
    assert default_for(w, one) is None


def test_c7_the_triage_job_passes_the_default_to_the_verdict(world, monkeypatch) -> None:
    """The caller of the read (SF-3b). Everything around the read is a stub, and
    the read itself runs on the real database. The stub item takes the member
    payer path. The GitHub payer path is in ``test_triage_github_r8.py``."""
    from gateway.align import triage
    from gateway.routes.projects import flags

    w = world
    _wanted, by_title, _plain = _board(w)
    one = str(by_title["one"].id)
    seen: dict[str, Any] = {}

    class Item:
        words, task_id, digest, created_by = "text", one, "d", ADMIN_A
        source, source_ref = "github", "acme/widgets#1"
        github = False

    async def read_item(db: Any, org: str, task_id: str) -> Any:
        return Item()

    async def no(*args: Any, **kwargs: Any) -> bool:
        return False

    async def payer(org: str, created_by: Any) -> str:
        return ADMIN_A

    async def settle(org: str, claim: Any) -> None:
        return None

    async def verdict(item: Any, **kwargs: Any) -> None:
        seen.update(kwargs)

    monkeypatch.setattr(flags, "triage_verdict_allowed", lambda org: True)
    monkeypatch.setattr(triage, "finder", lambda: object())
    monkeypatch.setattr(triage, "read_item", read_item)
    monkeypatch.setattr(triage, "blocked", no)
    monkeypatch.setattr(triage, "active_payer", payer)
    monkeypatch.setattr(triage, "_settle", settle)
    monkeypatch.setattr(triage.v, "triage_verdict", verdict)

    async def go() -> None:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            await triage.run_job(w.p.org_a, {"task_id": one}, None)

    asyncio.run(go())
    assert seen["default_project_id"] == w.s.team["id"]


# ── 8. Dark ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("flag", "value"), [
    ("github_app_enabled", False),
    ("github_app_orgs", ""),
    ("github_app_orgs", "00000000-0000-0000-0000-000000000001"),
])
def test_c8_with_the_flag_off_each_route_is_404(world, monkeypatch, flag, value) -> None:
    w = world
    team = w.s.team["id"]
    assert link(w, team).status_code == 200
    asked = len(w.gh.requests)
    monkeypatch.setattr(w.settings, flag, value, raising=False)
    for caller in (who(w), who(w, manage=False)):
        for resp in (read(w, team, caller), link(w, team, REPO_A2, caller),
                     unlink(w, team, caller), filtered(w, team, caller),
                     filtered(w, None, caller)):
            assert resp.status_code == 404, resp.text
            assert resp.json() == {"detail": "Not Found"}
    assert links(w) == a_link(w, team) and len(w.gh.requests) == asked
    plain = request(w, who(w), "GET", "/projects/tasks", params={"project_id": team})
    assert plain.status_code == 200, "the list with no filter stays"
    off = request(w, who(w), "GET", "/projects/tasks",
                  params={"project_id": team, "from_issues": "false"})
    assert off.status_code == 200
