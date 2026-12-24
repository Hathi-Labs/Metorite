"""R8 — GitHub issues on the board (WS-SF SF-7, task 4314).

Spec: ``project-docs/specs/software_factory.md`` §4.2. A real Postgres (the
promoted phase-4 catalog, as the NON-privileged role), the real routers, the
real reconcile loop, signed webhooks of a recorded sample payload
(``tests/fixtures/github_issues_payloads.json``) and a fake GitHub on
``httpx.MockTransport``. No test calls GitHub.

The seven "Done when" facts of §4.2, and the tests that prove each:

1. ``test_f1_*``: the flag off is 404, and an org off the list, an unknown
   installation and a repo with no opt-in write nothing.
2. ``test_f2_*``: one triage task. A replay with Redis down and a reconcile of
   the same issue make no second one. A concurrent webhook and reconcile make
   one task.
3. ``test_f3_*``: two orgs on two installations never meet, and the database
   refuses a project or a task of another org.
4. ``test_f4_*``: an edit follows the table, an older edit changes nothing,
   and the vector job has a payer.
5. ``test_f5_*``: a reopen moves a done task, and a close changes no status
   and notes once.
6. ``test_f6_*``: the reconcile creates no task for an issue older than the
   opt-in time, and it keeps its cursor behind a deferred issue.
7. ``test_f7_*``: the opt-in route.

R7, the mutations. Each one was run by hand on 2026-11-30, turned the named
test red, and was undone. M4 stayed green at first, so its test got the
assert between the two replays. M8 needs both halves: with the lock alone
removed, the claim still holds and the test stays green.

* M1 ``_REPO_LOCK_SQL`` loses ``AND issues_enabled`` ->
  ``test_f1_a_repo_with_no_opt_in_writes_nothing``.
* M2 ``_REPO_LOCK_SQL`` loses ``AND installation_id = :i`` ->
  ``test_f1_another_installation_of_the_row_writes_nothing``.
* M3 ``_update`` loses the ``stale`` test ->
  ``test_f4_an_older_edit_changes_nothing``.
* M4 ``_update`` loses the ``replay`` test ->
  ``test_f4_a_replay_of_an_earlier_event_of_the_same_second_changes_nothing``.
* M5 ``_create`` loses the ``DAILY_CAP`` test ->
  ``test_f6_the_cap_holds_both_paths_and_the_cursor``.
* M6 ``_may_create`` answers True for a list read ->
  ``test_f6_the_reconcile_creates_only_for_a_new_open_issue``.
* M7 the text update loses the ``written`` test ->
  ``test_f4_a_person_edit_stays_and_one_note_says_so``.
* M8 ``_REPO_LOCK_SQL`` loses ``FOR UPDATE`` and ``_CLAIM_SQL`` loses
  ``ON CONFLICT … DO NOTHING`` ->
  ``test_f2_a_second_writer_waits_and_makes_no_second_task``.
* M9 the route skips ``open_project`` for a named project ->
  ``test_f7_a_project_the_caller_cannot_open_is_404``.
* M10 ``capture_intake`` accepts the source ``github`` ->
  ``test_f2_a_request_cannot_send_the_github_source``.
* M11 the 560 trigger of the repo table returns NEW with no check ->
  ``test_f3_the_database_refuses_a_row_of_another_org``.
* M12 ``read_state`` drops the GitHub payer ->
  ``test_f4_the_vector_job_bills_the_admin_who_opted_in``.
* M13 the PUT loses ``_REQUIRE_MANAGE`` ->
  ``test_f7_a_member_without_manage_is_refused``.
* M14 ``parse_issue`` keeps a pull request ->
  ``test_f1_a_pull_request_and_an_unhandled_action_write_nothing``.
* M15 ``_update`` writes into an archived or sealed project ->
  ``test_f4_an_archived_or_sealed_project_takes_no_write``.
* M16 ``_repo_out`` shows each project id ->
  ``test_f7_the_list_merges_the_settings_and_suggests``.
* M17 a deferred issue does not hold the cursor ->
  ``test_f6_the_cap_holds_both_paths_and_the_cursor``.
* M18 ``_create`` skips ``intake_refusal`` ->
  ``test_f2_an_intake_project_that_takes_no_task_is_skipped_not_500``.
* M19 the task lock joins the status again (``FOR UPDATE OF t``) ->
  ``test_f4_a_status_move_during_the_apply_is_not_a_delete``.
* M20 the reconcile reads a repo that the installation does not list ->
  ``test_f6_a_repo_that_the_installation_dropped_is_not_read``.
* M21 ``_update`` makes a deleted task again ->
  ``test_f2_a_deleted_task_never_comes_back``.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_github_issues_r8.py -q -rs
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import hmac
import json
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.jobs import worker
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _github_r8 as g
from tests.unit._agent_board_r8 import project
from tests.unit._tenant_ladder import _exec_file, tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_task_vectors_r8 import _member_of

pytestmark = _DB_GATE

REAL_CLIENT = httpx.AsyncClient
SECRET = "r8-webhook-secret"
INSTALL_A, INSTALL_B = 8101, 8202
REPO_A, REPO_A2, REPO_B = 880001, 880002, 990001
NAME_A, NAME_A2, NAME_B = "Acme/Widgets", "Acme/Gadgets", "Beta/Things"
DOMAIN = "sf7-r8.test"
ADMIN_A, ADMIN_A2, ADMIN_B = (f"{n}@{DOMAIN}" for n in ("admin-a", "admin-a2", "admin-b"))
#: The opt-in time of a seeded repo. Each sample issue is newer.
OPTED = "2026-11-01T00:00:00Z"
ACTOR = "system:github"

SAMPLE = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "github_issues_payloads.json")
    .read_text(encoding="utf-8")
)
_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"


def at(minute: int, second: int = 0) -> str:
    return f"2026-11-02T10:{minute:02d}:{second:02d}Z"


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def issue(
    number: int = 5, *, title: str = "The extruder stops", body: str | None = "Layer 40.",
    state: str = "open", labels: tuple[str, ...] = ("bug",), created: str = at(0),
    updated: str | None = None,
) -> dict[str, Any]:
    """One issue in the recorded shape."""
    item = copy.deepcopy(SAMPLE["webhook"]["issue"])
    item.update(number=number, title=title, body=body, state=state,
                labels=[{"id": i, "name": n} for i, n in enumerate(labels)],
                created_at=created, updated_at=updated or created)
    return item


# ── A fake GitHub ───────────────────────────────────────────────────────────


class FakeGitHub:
    def __init__(self, world: Any) -> None:
        self.w = world
        self.requests: list[str] = []
        self.open_at_call: list[int] = []
        self.repos: dict[int, list[tuple[int, str]]] = {
            INSTALL_A: [(REPO_A, NAME_A), (REPO_A2, NAME_A2)],
            INSTALL_B: [(REPO_B, NAME_B)],
        }
        self.issues: dict[str, list[dict]] = {}
        self.rate_limited = False
        #: A page size above this answers a body that the HTTP door refuses.
        self.too_large_over: int | None = None

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append(path)
        self.open_at_call.append(self.w.opened["n"])
        if path.endswith("/access_tokens"):
            iid = path.split("/")[-2]
            return httpx.Response(201, json={"token": f"ghs_{iid}",
                                             "expires_at": "2099-01-01T00:00:00Z"})
        if path == "/installation/repositories":
            iid = int(request.headers["authorization"].rsplit("_", 1)[1])
            listed = [{"id": i, "full_name": n, "private": True, "extra": "ignored"}
                      for i, n in self.repos.get(iid, [])]
            return httpx.Response(200, json={"total_count": len(listed),
                                             "repositories": listed})
        if path.startswith("/repos/") and path.endswith("/issues"):
            if self.rate_limited:
                return httpx.Response(403, json={"message": "rate limit"},
                                      headers={"x-ratelimit-remaining": "0"})
            query = request.url.params
            assert (query["state"], query["sort"], query["direction"]) == (
                "all", "updated", "asc")
            size, page = int(query["per_page"]), int(query["page"])
            if self.too_large_over is not None and size > self.too_large_over:
                return httpx.Response(200, content=b" " * (2 * 1024 * 1024 + 1))
            name = path[len("/repos/"):-len("/issues")]
            since = _time(query["since"])
            found = sorted((i for i in self.issues.get(name, [])
                            if _time(i["updated_at"]) >= since),
                           key=lambda i: (_time(i["updated_at"]), i["number"]))
            return httpx.Response(200, json=found[(page - 1) * size: page * size])
        return httpx.Response(404, json={})

    def issue_reads(self) -> list[str]:
        return [r for r in self.requests if r.endswith("/issues")]


# ── The world ───────────────────────────────────────────────────────────────


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _type(p: Any, org: str, root: str, name: str) -> str:
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_task_types (organization_id, project_id, name) "
            "VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :n) RETURNING id"),
            {"o": org, "p": root, "n": name}).scalar())


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    """Org A: a space with two projects, a second space that only ADMIN_A2
    opens, and the types Bug and Ticket. Org B: one space and one project."""
    p = promoted
    g.grant_lookup(p)
    for email, org in ((ADMIN_A, p.org_a), (ADMIN_A2, p.org_a), (ADMIN_B, p.org_b)):
        _member_of(p, email, org)

    class S:
        pass

    s = S()
    s.p = p
    s.space = project(p, p.org_a, ADMIN_A, grant=ADMIN_A)
    s.team = project(p, p.org_a, ADMIN_A, parent=s.space)
    s.queue = project(p, p.org_a, ADMIN_A, parent=s.space)
    s.hidden_space = project(p, p.org_a, ADMIN_A2, grant=ADMIN_A2)
    s.hidden = project(p, p.org_a, ADMIN_A2, parent=s.hidden_space)
    s.space_b = project(p, p.org_b, ADMIN_B, grant=ADMIN_B)
    s.team_b = project(p, p.org_b, ADMIN_B, parent=s.space_b)
    s.bug = _type(p, p.org_a, s.space["id"], "Bug")
    s.feature = _type(p, p.org_a, s.space["id"], "Feature")
    s.ticket = _type(p, p.org_a, s.space["id"], "Ticket")
    s.bug_b = _type(p, p.org_b, s.space_b["id"], "bug")
    return s


@pytest.fixture
def world(seeded, monkeypatch, tmp_path):
    from gateway import github_issues, github_reconcile_loop, github_sync
    from gateway.routes import integrations
    from gateway.routes.projects import github_merge

    p = seeded.p
    settings = g.configure_app(monkeypatch, g.make_private_key(tmp_path))
    monkeypatch.setattr(settings, "task_vectors_orgs", "", raising=False)
    monkeypatch.setattr(settings, "align_jobs_orgs", "", raising=False)
    redis = g.use_redis(monkeypatch)
    projects = [seeded.team["id"], seeded.queue["id"], seeded.hidden["id"],
                seeded.team_b["id"], seeded.space["id"]]

    def wipe() -> None:
        g.clear_github(p)
        _exec(p, "DELETE FROM pm_github_repos")
        _exec(p, "DELETE FROM jobs WHERE kind = 'task.embed'")
        _exec(p, "DELETE FROM pm_tasks WHERE project_id = ANY(CAST(:ps AS uuid[]))",
              ps=projects)
        _exec(p, "UPDATE pm_projects SET archived_at = NULL, personal_owner = NULL, "
                 "sealed_at = NULL WHERE id = ANY(CAST(:ps AS uuid[]))", ps=projects)

    wipe()
    g.seed_github_row(p, p.org_a, INSTALL_A)
    g.seed_github_row(p, p.org_b, INSTALL_B)

    class W:
        pass

    w = W()
    w.s, w.p, w.redis, w.settings = seeded, p, redis, settings
    w.opened = {"n": 0}
    real = github_sync.tenant_session

    @asynccontextmanager
    async def counted(*args: Any, **kwargs: Any):
        w.opened["n"] += 1
        try:
            async with real(*args, **kwargs) as db:
                yield db
        finally:
            w.opened["n"] -= 1

    for module in (github_sync, github_reconcile_loop, github_issues):
        monkeypatch.setattr(module, "tenant_session", counted)
    w.events = []

    async def _emit(name: str, payload: dict) -> None:
        w.events.append((name, payload))

    monkeypatch.setattr(github_merge, "emit", _emit)
    w.audits = []
    monkeypatch.setattr(integrations, "audit_integration",
                        lambda user, org, target, **kw: w.audits.append((org, target, kw)))
    w.gh = FakeGitHub(w)
    g.patch_github(monkeypatch, w.gh.handle, REAL_CLIENT)
    yield w
    wipe()


def opt_in(
    w: Any, *, org: str | None = None, install: int = INSTALL_A, repo: int = REPO_A,
    name: str = NAME_A, intake: str | None = "team", linked: str | None = None,
    enabled: bool = True, by: str = ADMIN_A, since: str = OPTED,
) -> None:
    """One stored repo, written by the superuser."""
    org = org or w.p.org_a
    intake_id = w.s.team["id"] if intake == "team" else intake
    _exec(w.p, "INSERT INTO pm_github_repos (organization_id, repo_id, installation_id, "
               "full_name, issues_enabled, enabled_at, enabled_by, intake_project_id, "
               "linked_project_id) VALUES (CAST(:o AS uuid), :r, :i, :n, :on, "
               "CAST(:since AS timestamptz), :by, CAST(:proj AS uuid), CAST(:l AS uuid))",
          o=org, r=repo, i=install, n=name, on=enabled, since=_time(since), by=by,
          proj=intake_id, l=linked)


async def _post(
    w: Any, action: str, item: dict, *, install: int = INSTALL_A, repo: int = REPO_A,
    name: str = NAME_A, delivery: str | None = None, extra: dict | None = None,
) -> httpx.Response:
    """One signed ``issues`` delivery, inside the caller's engine scope."""
    from fastapi import FastAPI
    from gateway.routes.github import webhook

    payload = copy.deepcopy(SAMPLE["webhook"])
    payload.update(action=action, issue=item)
    payload["installation"]["id"] = install
    payload["repository"].update(id=repo, full_name=name)
    payload.update(extra or {})
    body = json.dumps(payload).encode()
    headers = {
        "X-GitHub-Event": "issues", "X-GitHub-Delivery": delivery or str(uuid.uuid4()),
        "X-Hub-Signature-256": "sha256=" + hmac.new(
            SECRET.encode(), body, hashlib.sha256).hexdigest(),
        "Content-Type": "application/json",
    }
    app = FastAPI()
    app.include_router(webhook.router)
    async with REAL_CLIENT(transport=httpx.ASGITransport(app=app),
                           base_url="http://gateway.test") as client:
        return await client.post("/webhooks/github", content=body, headers=headers)


def send(w: Any, action: str, item: dict, *, expect: int = 200, **kwargs: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            return await _post(w, action, item, **kwargs)

    resp = asyncio.run(go())
    assert resp.status_code == expect, resp.text
    return resp


def tick(w: Any, org: str | None = None) -> Any:
    """One reconcile tick of one org, through the real loop."""
    from gateway import github_reconcile_loop

    async def go() -> Any:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            return await github_reconcile_loop.run_org(org or w.p.org_a, str(uuid.uuid4()))

    return asyncio.run(go())


def rows(w: Any, org: str | None = None) -> list[Any]:
    return g.rows(w.p, "SELECT * FROM pm_github_issues WHERE organization_id = "
                       "CAST(:o AS uuid) ORDER BY repo_id, issue_number",
                  o=org or w.p.org_a)


def tasks_in(w: Any, project_id: str | None = None) -> list[Any]:
    return g.rows(w.p, "SELECT t.*, s.category, ty.name AS type_name FROM pm_tasks t "
                       "JOIN pm_task_statuses s ON s.id = t.status_id "
                       "LEFT JOIN pm_task_types ty ON ty.id = t.type_id "
                       "WHERE t.project_id = CAST(:proj AS uuid) ORDER BY t.task_number",
                  proj=project_id or w.s.team["id"])


def the_task(w: Any) -> Any:
    (task,) = tasks_in(w)
    return task


def notes(w: Any, task_id: Any) -> list[str]:
    """The system lines of GitHub, without the capture line."""
    return [r.body for r in g.rows(
        w.p, "SELECT body FROM pm_activities WHERE task_id = :t AND type = 'system' "
             "AND created_by = :a AND body <> 'Captured to intake' "
             "ORDER BY created_at, id", t=task_id, a=ACTOR)]


def move_to(w: Any, task_id: Any, category: str) -> None:
    _exec(w.p, "UPDATE pm_tasks SET status_id = CAST(:s AS uuid), completed_at = "
               "CASE WHEN :c = 'done' THEN now() END WHERE id = :t",
          s=w.s.team["lanes"][category], c=category, t=task_id)


def stored(w: Any, repo: int = REPO_A) -> Any:
    (row,) = g.rows(w.p, "SELECT * FROM pm_github_repos WHERE organization_id = "
                         "CAST(:o AS uuid) AND repo_id = :r", o=w.p.org_a, r=repo)
    return row


def nothing_written(w: Any) -> None:
    assert rows(w, w.p.org_a) == [] and rows(w, w.p.org_b) == []
    assert tasks_in(w) == [] and tasks_in(w, w.s.team_b["id"]) == []
    assert w.events == []


# ── 0. The tables ───────────────────────────────────────────────────────────


def test_the_suite_runs_as_a_role_that_cannot_bypass_rls(world) -> None:
    async def go() -> Any:
        async with tenant_engine_scope(g.app_dsn(world.p)), tenant_session(world.p.org_a) as db:
            return (await db.execute(text(
                "SELECT rolbypassrls, rolsuper FROM pg_roles "
                "WHERE rolname = current_user"))).fetchone()

    bypass, superuser = asyncio.run(go())
    assert bypass is False and superuser is False


def test_the_migration_forces_rls_and_replays(world) -> None:
    w = world
    (path,) = [f for f in _MIGRATIONS.glob("*.sql")
               if "CREATE TABLE IF NOT EXISTS pm_github_repos" in f.read_text(encoding="utf-8")]
    for table in ("pm_github_repos", "pm_github_issues"):
        _exec(w.p, f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
        _exec(w.p, f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        _exec(w.p, f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    for _ in range(2):
        with w.p.admin_engine.begin() as c:
            _exec_file(c, str(path))
    found = g.rows(w.p, "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                        "WHERE relname IN ('pm_github_repos', 'pm_github_issues') "
                        "AND relkind = 'r' ORDER BY relname")
    assert [tuple(r) for r in found] == [
        ("pm_github_issues", True, True), ("pm_github_repos", True, True)]
    # The second opt-in of SF-8 (task 4315): nullable, and off by default.
    (column,) = g.rows(
        w.p, "SELECT is_nullable, column_default, data_type "
             "FROM information_schema.columns WHERE table_name = 'pm_github_repos' "
             "AND column_name = 'writeback_enabled'")
    assert tuple(column) == ("YES", "false", "boolean")


# ── 1. Off means nothing ────────────────────────────────────────────────────


def test_f1_the_flag_off_is_404(world, monkeypatch) -> None:
    from gateway.routes.github import connect

    w = world
    opt_in(w)
    monkeypatch.setattr(w.settings, "github_app_enabled", False, raising=False)
    send(w, "opened", issue(), expect=404)
    admin = g.user(ADMIN_A, w.p.org_a)
    for method, path, body in (
            ("GET", "/integrations/github/app/repos", None),
            ("PUT", f"/integrations/github/app/repos/{REPO_A}", {"issues_enabled": False})):
        resp = route(w, admin, method, path, body, connect=connect)
        assert resp.status_code == 404, resp.text
    result = tick(w)
    assert result.claimed is False
    nothing_written(w)
    assert w.gh.requests == []


def test_f1_an_org_off_the_list_writes_nothing(world, monkeypatch) -> None:
    from gateway.routes.github import connect

    w = world
    opt_in(w)
    monkeypatch.setattr(w.settings, "github_app_orgs", w.p.org_b, raising=False)
    send(w, "opened", issue(), expect=202)
    resp = route(w, g.user(ADMIN_A, w.p.org_a), "GET", "/integrations/github/app/repos",
                 connect=connect)
    assert resp.status_code == 404
    assert tick(w).claimed is False
    nothing_written(w)
    assert w.gh.requests == [] and w.redis.items() == {}


def test_f1_an_unknown_installation_writes_nothing(world) -> None:
    w = world
    opt_in(w)
    send(w, "opened", issue(), install=999_999, expect=202,
         extra={"organization": {"id": w.p.org_a}})
    nothing_written(w)


@pytest.mark.parametrize("setup", ["no_row", "off"])
def test_f1_a_repo_with_no_opt_in_writes_nothing(world, setup) -> None:
    w = world
    if setup == "off":
        opt_in(w, enabled=False)
    send(w, "opened", issue())
    nothing_written(w)
    w.gh.issues[NAME_A] = [issue()]
    tick(w)
    nothing_written(w)
    assert w.gh.requests == [], "no enabled repo, so no GitHub call"


def test_f1_another_installation_of_the_row_writes_nothing(world) -> None:
    """The org installed the App again. The old row takes no issue."""
    w = world
    opt_in(w, install=111)
    send(w, "opened", issue())
    w.gh.issues[NAME_A] = [issue()]
    tick(w)
    nothing_written(w)


def test_f1_a_pull_request_and_an_unhandled_action_write_nothing(world) -> None:
    w = world
    opt_in(w)
    send(w, "opened", copy.deepcopy(SAMPLE["pull_request_item"]))
    send(w, "assigned", issue())
    send(w, "deleted", issue())
    nothing_written(w)


# ── 2. One task ─────────────────────────────────────────────────────────────


def test_f2_an_opened_issue_makes_one_triage_task(world) -> None:
    w = world
    opt_in(w)
    long_title = "T" * 600
    send(w, "opened", issue(title=long_title, body="B" * 25_000 + "\x00"))
    task = the_task(w)
    assert (task.category, task.type_name, task.created_by) == ("triage", "Bug", ACTOR)
    # Task 6270: no person made it by hand, so the usage report must not count it.
    assert task.source == "automation", "a server capture stamps automation"
    assert task.title == "T" * 500 and len(task.description) == 20_000
    (wrapper,) = g.rows(w.p, "SELECT * FROM pm_intake WHERE task_id = :t", t=task.id)
    assert (wrapper.source, wrapper.source_ref, wrapper.created_by, wrapper.status) == (
        "github", "acme/widgets#5", ACTOR, "pending")
    (row,) = rows(w)
    assert (row.task_id, row.issue_number, row.state) == (task.id, 5, "open")
    assert stored(w).full_name == NAME_A
    # The event holds ids and the source only. An outsider writes the title.
    assert w.events == [("pm.intake.captured", {
        "task_id": str(task.id), "project_id": w.s.team["id"], "source": "github"})]


def test_f2_the_text_is_cleaned_and_an_empty_title_gets_words(world) -> None:
    w = world
    opt_in(w)
    send(w, "opened", issue(title="  ", body="a\x00b\ud800c"))
    task = the_task(w)
    assert task.title == f"GitHub issue {NAME_A}#5" and task.description == "ab?c"


@pytest.mark.parametrize("labels", [("Enhancement",), ("bug", "feature")])
def test_f2_a_feature_label_takes_no_type(world, labels) -> None:
    w = world
    opt_in(w)
    send(w, "opened", issue(labels=labels))
    assert the_task(w).type_name is None


def test_f2_a_replay_with_redis_down_makes_no_second_task(world, monkeypatch) -> None:
    from gateway.routes.github import webhook

    w = world
    opt_in(w)

    def broken() -> Any:
        raise ConnectionError("redis is down")

    monkeypatch.setattr(webhook, "_redis", broken)
    guid = str(uuid.uuid4())
    for _ in range(3):
        send(w, "opened", issue(), delivery=guid)
    task = the_task(w)
    assert len(rows(w)) == 1 and notes(w, task.id) == []
    assert [name for name, _ in w.events] == ["pm.intake.captured"]
    w.gh.issues[NAME_A] = [issue()]
    assert tick(w).issues_created == 0
    assert len(tasks_in(w)) == 1 and notes(w, task.id) == []
    assert len(w.events) == 1
    assert w.gh.issue_reads(), "the reconcile did read the issue"


def test_f2_a_concurrent_webhook_and_reconcile_make_one_task(world) -> None:
    from gateway import github_reconcile_loop

    w = world
    opt_in(w)
    w.gh.issues[NAME_A] = [issue(n) for n in range(1, 7)]

    async def go() -> list[Any]:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            return list(await asyncio.gather(
                github_reconcile_loop.run_org(w.p.org_a, "concurrent"),
                *(_post(w, "opened", issue(n)) for n in range(1, 7)),
                *(_post(w, "opened", issue(n)) for n in range(1, 7)),
            ))

    results = asyncio.run(go())
    assert [r.status_code for r in results[1:]] == [200] * 12
    assert len(tasks_in(w)) == 6 and len(rows(w)) == 6
    assert len(w.events) == 6
    assert all(notes(w, t.id) == [] for t in tasks_in(w))


def test_f2_a_second_writer_waits_and_makes_no_second_task(world) -> None:
    """The first writer holds its transaction open. The second one, for the same
    issue, waits for it and then finds the row."""
    from gateway import github_issues

    w = world
    opt_in(w)
    parsed = github_issues.parse_issue(issue())

    async def go() -> tuple[str, str, bool]:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            claimed, release = asyncio.Event(), asyncio.Event()

            async def first() -> str:
                async with tenant_session(w.p.org_a) as db:
                    out = await github_issues.apply_issue(
                        db, w.p.org_a, installation_id=INSTALL_A, repo_id=REPO_A,
                        issue=parsed, action="opened")
                    claimed.set()
                    await release.wait()
                return out.word

            async def second() -> str:
                async with tenant_session(w.p.org_a) as db:
                    return (await github_issues.apply_issue(
                        db, w.p.org_a, installation_id=INSTALL_A, repo_id=REPO_A,
                        issue=parsed)).word

            one = asyncio.create_task(first())
            await claimed.wait()
            two = asyncio.create_task(second())
            await asyncio.sleep(1.0)
            waited = not two.done()
            release.set()
            return await one, await two, waited

    first_word, second_word, waited = asyncio.run(go())
    assert (first_word, second_word, waited) == ("created", "unchanged", True)
    assert len(tasks_in(w)) == 1 and len(rows(w)) == 1


def test_f2_the_cap_holds_between_two_writers_of_one_repo(world, monkeypatch) -> None:
    """The cap counts rows, so a second writer must wait for the lock of the
    repo before it counts. The claim cannot hold this: the issues differ."""
    from gateway import github_issues

    w = world
    opt_in(w)
    monkeypatch.setattr(github_issues, "DAILY_CAP", 1)

    async def go() -> tuple[str, str, bool]:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            claimed, release = asyncio.Event(), asyncio.Event()

            async def write(number: int, hold: bool) -> str:
                async with tenant_session(w.p.org_a) as db:
                    out = await github_issues.apply_issue(
                        db, w.p.org_a, installation_id=INSTALL_A, repo_id=REPO_A,
                        issue=github_issues.parse_issue(issue(number)), action="opened")
                    if hold:
                        claimed.set()
                        await release.wait()
                return out.word

            one = asyncio.create_task(write(1, True))
            await claimed.wait()
            two = asyncio.create_task(write(2, False))
            await asyncio.sleep(1.0)
            waited = not two.done()
            release.set()
            return await one, await two, waited

    assert asyncio.run(go()) == ("created", "capped", True)
    assert len(tasks_in(w)) == 1 and len(rows(w)) == 1


def test_f2_a_deleted_task_never_comes_back(world) -> None:
    w = world
    opt_in(w)
    send(w, "opened", issue())
    _exec(w.p, "DELETE FROM pm_tasks WHERE id = :t", t=the_task(w).id)
    (row,) = rows(w)
    assert row.task_id is None, "the row stays as the tombstone"
    send(w, "opened", issue(updated=at(1)))
    send(w, "reopened", issue(updated=at(2)))
    w.gh.issues[NAME_A] = [issue(updated=at(3))]
    tick(w)
    assert tasks_in(w) == [] and len(rows(w)) == 1


@pytest.mark.parametrize("sql", [
    "archived_at = now()", "personal_owner = 'admin-a@sf7-r8.test'", "sealed_at = now()",
])
def test_f2_an_intake_project_that_takes_no_task_is_skipped_not_500(world, sql) -> None:
    w = world
    opt_in(w)
    _exec(w.p, f"UPDATE pm_projects SET {sql} WHERE id = CAST(:proj AS uuid)",
          proj=w.s.team["id"])
    send(w, "opened", issue())
    w.gh.issues[NAME_A] = [issue()]
    result = tick(w)
    assert result.issues_created == 0
    assert rows(w) == [] and tasks_in(w) == [] and w.events == []
    assert stored(w).cursor_at is None, "a skipped issue holds the cursor"
    _exec(w.p, "UPDATE pm_projects SET archived_at = NULL, personal_owner = NULL, "
               "sealed_at = NULL WHERE id = CAST(:proj AS uuid)", proj=w.s.team["id"])
    assert tick(w).issues_created == 1 and len(tasks_in(w)) == 1


@pytest.mark.parametrize("intake", [None, "space"])
def test_f2_a_missing_intake_project_or_a_space_is_skipped(world, intake) -> None:
    w = world
    opt_in(w, intake=w.s.space["id"] if intake else None)
    send(w, "opened", issue())
    assert rows(w) == [] and tasks_in(w, w.s.space["id"]) == []


def test_f2_a_linked_project_is_never_a_silent_intake(world) -> None:
    """A repo whose intake project was deleted makes no task. A link never
    moves the issue text to another project."""
    w = world
    opt_in(w, intake=None, linked=w.s.queue["id"])
    send(w, "opened", issue())
    assert rows(w) == [] and tasks_in(w, w.s.queue["id"]) == [] and tasks_in(w) == []


def test_f2_a_request_cannot_send_the_github_source(world) -> None:
    from gateway.routes.projects import router

    w = world
    member = UserContext(email=ADMIN_A, role=UserRole.EMPLOYEE,
                         access=build_access(["feature:projects"]),
                         organization_id=w.p.org_a)
    for source in ("github", " GitHub "):
        resp = route(w, member, "POST", "/projects/intake",
                     {"project_id": w.s.team["id"], "title": "x", "source": source},
                     routers=[router])
        assert resp.status_code == 422, resp.text
    assert tasks_in(w) == []


# ── 3. Two orgs ─────────────────────────────────────────────────────────────


def test_f3_two_orgs_on_two_installations_never_meet(world) -> None:
    w = world
    opt_in(w)
    opt_in(w, org=w.p.org_b, install=INSTALL_B, repo=REPO_B, name=NAME_B,
           intake=w.s.team_b["id"], by=ADMIN_B)
    send(w, "opened", issue())
    assert len(tasks_in(w)) == 1 and tasks_in(w, w.s.team_b["id"]) == []
    assert rows(w, w.p.org_b) == []
    send(w, "opened", issue(), install=INSTALL_B, repo=REPO_B, name=NAME_B)
    (task_b,) = tasks_in(w, w.s.team_b["id"])
    assert str(task_b.organization_id) == w.p.org_b and task_b.type_name == "bug"
    assert len(rows(w)) == 1 and len(rows(w, w.p.org_b)) == 1

    async def seen_by(org: str) -> list[str]:
        async with tenant_engine_scope(g.app_dsn(w.p)), tenant_session(org) as db:
            found = await db.execute(text(
                "SELECT organization_id::text FROM pm_github_repos UNION ALL "
                "SELECT organization_id::text FROM pm_github_issues"))
            return [r[0] for r in found.fetchall()]

    assert asyncio.run(seen_by(w.p.org_a)) == [w.p.org_a] * 2
    assert asyncio.run(seen_by(w.p.org_b)) == [w.p.org_b] * 2


def test_f3_an_installation_of_a_cannot_reach_a_repo_only_b_opted_in(world) -> None:
    w = world
    opt_in(w, org=w.p.org_b, install=INSTALL_B, repo=REPO_B, name=NAME_B,
           intake=w.s.team_b["id"], by=ADMIN_B)
    send(w, "opened", issue(), install=INSTALL_A, repo=REPO_B, name=NAME_B,
         extra={"organization": {"id": w.p.org_b}})
    nothing_written(w)
    w.gh.issues[NAME_B] = [issue()]
    tick(w, w.p.org_a)
    nothing_written(w)


def _refused(p: Any, sql: str, **params: Any) -> str:
    try:
        _exec(p, sql, **params)
    except DBAPIError as exc:
        return str(getattr(exc.orig, "sqlstate", ""))
    return ""


def test_f3_the_database_refuses_a_row_of_another_org(world) -> None:
    """As the superuser, which RLS does not stop."""
    w = world
    opt_in(w)
    send(w, "opened", issue())
    for column in ("intake_project_id", "linked_project_id"):
        assert _refused(
            w.p, f"UPDATE pm_github_repos SET {column} = CAST(:v AS uuid) "
                 "WHERE repo_id = :r", v=w.s.team_b["id"], r=REPO_A) == "23503", column
    assert _refused(
        w.p, "INSERT INTO pm_github_repos (organization_id, repo_id, installation_id, "
             "full_name, intake_project_id) VALUES (CAST(:o AS uuid), 5, 5, 'a/b', "
             "CAST(:proj AS uuid))", o=w.p.org_a, proj=w.s.team_b["id"]) == "23503"
    other = g.seed_task(w.p, w.p.org_b, ADMIN_B)
    assert _refused(w.p, "UPDATE pm_github_issues SET task_id = CAST(:t AS uuid)",
                    t=other) == "23503"
    assert _refused(
        w.p, "INSERT INTO pm_github_issues (organization_id, repo_id, issue_number, "
             "task_id, issue_updated_at, state, seen_hash, written_hash) VALUES "
             "(CAST(:o AS uuid), :r, 99, CAST(:t AS uuid), now(), 'open', 'x', 'x')",
        o=w.p.org_a, r=REPO_A, t=other) == "23503"
    # An issue row cannot name the repo row of another org.
    assert _refused(
        w.p, "INSERT INTO pm_github_issues (organization_id, repo_id, issue_number, "
             "issue_updated_at, state, seen_hash, written_hash) VALUES "
             "(CAST(:o AS uuid), :r, 99, now(), 'open', 'x', 'x')",
        o=w.p.org_b, r=REPO_A) == "23503"


def test_f3_a_project_delete_keeps_the_repo_and_one_link_for_each_project(world) -> None:
    w = world
    space = project(w.p, w.p.org_a, ADMIN_A, grant=ADMIN_A)
    child = project(w.p, w.p.org_a, ADMIN_A, parent=space)
    opt_in(w, intake=child["id"], linked=space["id"])
    assert _refused(
        w.p, "INSERT INTO pm_github_repos (organization_id, repo_id, installation_id, "
             "full_name, linked_project_id) VALUES (CAST(:o AS uuid), 6, 6, 'a/b', "
             "CAST(:proj AS uuid))", o=w.p.org_a, proj=space["id"]) == "23505"
    _exec(w.p, "DELETE FROM pm_projects WHERE id = CAST(:proj AS uuid)", proj=space["id"])
    row = stored(w)
    assert (row.intake_project_id, row.linked_project_id) == (None, None)
    assert row.issues_enabled is True


# ── 4. The edits ────────────────────────────────────────────────────────────


def _opened(w: Any, **kwargs: Any) -> Any:
    opt_in(w)
    send(w, "opened", issue(**kwargs))
    return the_task(w)


def test_f4_an_edit_in_triage_updates_the_text_with_no_note(world) -> None:
    w = world
    task = _opened(w)
    send(w, "edited", issue(title="Now at layer 41", body="More.", updated=at(1)))
    after = the_task(w)
    assert (after.id, after.title, after.description) == (task.id, "Now at layer 41", "More.")
    assert notes(w, task.id) == []
    # The next edit compares with the text that Metorite wrote last.
    send(w, "edited", issue(title="Layer 42", body=None, updated=at(2)))
    after = the_task(w)
    assert (after.title, after.description) == ("Layer 42", None)
    assert notes(w, task.id) == [] and [n for n, _ in w.events] == ["pm.intake.captured"]


def test_f4_an_older_edit_changes_nothing(world) -> None:
    w = world
    task = _opened(w)
    send(w, "edited", issue(title="Newer", updated=at(5)))
    send(w, "edited", issue(title="Older", labels=("feature",), state="closed",
                            updated=at(4)))
    after = the_task(w)
    assert (after.title, after.type_name) == ("Newer", "Bug")
    assert notes(w, task.id) == []
    (row,) = rows(w)
    assert (row.state, row.issue_updated_at) == ("open", _time(at(5)))


def test_f4_a_replay_of_an_earlier_event_of_the_same_second_changes_nothing(
    world,
) -> None:
    w = world
    task = _opened(w)
    first = issue(title="First", updated=at(1))
    second = issue(title="Second", updated=at(1))
    send(w, "edited", first)
    send(w, "edited", second)
    assert the_task(w).title == "Second"
    send(w, "edited", first)
    assert the_task(w).title == "Second", "a replay of the earlier event wrote"
    send(w, "edited", second)
    assert the_task(w).title == "Second" and notes(w, task.id) == []


def test_f4_a_label_of_the_same_second_as_the_open_applies(world) -> None:
    w = world
    _opened(w, labels=())
    assert the_task(w).type_name == "Bug"
    send(w, "labeled", issue(labels=("enhancement",)))
    assert the_task(w).type_name is None
    send(w, "unlabeled", issue(labels=(), updated=at(1)))
    assert the_task(w).type_name == "Bug"


def test_f4_a_type_that_a_person_set_stays(world) -> None:
    w = world
    task = _opened(w)
    _exec(w.p, "UPDATE pm_tasks SET type_id = CAST(:y AS uuid) WHERE id = :t",
          y=w.s.ticket, t=task.id)
    send(w, "labeled", issue(labels=("enhancement",), updated=at(1)))
    send(w, "unlabeled", issue(labels=("bug",), updated=at(2)))
    assert the_task(w).type_name == "Ticket"


def test_f4_a_person_edit_stays_and_one_note_says_so(world) -> None:
    w = world
    task = _opened(w)
    _exec(w.p, "UPDATE pm_tasks SET title = 'A person wrote this' WHERE id = :t", t=task.id)
    changed = issue(title="SECRET NEW TITLE", body="SECRET NEW BODY", updated=at(1))
    send(w, "edited", changed)
    send(w, "edited", changed)
    w.gh.issues[NAME_A] = [changed]
    tick(w)
    assert the_task(w).title == "A person wrote this"
    assert notes(w, task.id) == [
        f"The GitHub issue changed: https://github.com/{NAME_A}/issues/5"]
    assert "SECRET" not in str(g.rows(
        w.p, "SELECT body, meta FROM pm_activities WHERE task_id = :t "
             "AND created_at > :c", t=task.id, c=task.created_at))


def test_f4_a_task_out_of_triage_gets_a_note_and_keeps_its_text(world) -> None:
    w = world
    task = _opened(w)
    move_to(w, task.id, "todo")
    send(w, "edited", issue(title="Changed", labels=("feature",), updated=at(1)))
    after = the_task(w)
    assert (after.title, after.type_name) == (task.title, "Bug")
    assert len(notes(w, task.id)) == 1
    # A label change alone writes no note.
    send(w, "labeled", issue(title="Changed", labels=("x",), updated=at(2)))
    assert len(notes(w, task.id)) == 1


def test_f4_a_status_move_during_the_apply_is_not_a_delete(world) -> None:
    """A person moves the task while the apply waits for its row. The apply
    reads the task as moved, and never as deleted."""
    from gateway import github_issues

    w = world
    task = _opened(w)
    changed = github_issues.parse_issue(issue(title="Changed", updated=at(1)))

    async def go() -> tuple[str, bool]:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            locked, release = asyncio.Event(), asyncio.Event()

            async def person() -> None:
                async with tenant_session(w.p.org_a) as db:
                    await db.execute(text(
                        "UPDATE pm_tasks SET status_id = CAST(:s AS uuid) "
                        "WHERE id = CAST(:t AS uuid)"),
                        {"s": w.s.team["lanes"]["todo"], "t": str(task.id)})
                    locked.set()
                    await release.wait()

            async def github() -> str:
                async with tenant_session(w.p.org_a) as db:
                    return (await github_issues.apply_issue(
                        db, w.p.org_a, installation_id=INSTALL_A, repo_id=REPO_A,
                        issue=changed, action="edited")).word

            mover = asyncio.create_task(person())
            await locked.wait()
            applying = asyncio.create_task(github())
            await asyncio.sleep(1.0)
            waited = not applying.done()
            release.set()
            await mover
            return await applying, waited

    word, waited = asyncio.run(go())
    assert (word, waited) == ("updated", True)
    after = the_task(w)
    assert (after.category, after.title) == ("todo", task.title)
    assert len(notes(w, task.id)) == 1


@pytest.mark.parametrize("column", ["archived_at", "sealed_at"])
def test_f4_an_archived_or_sealed_project_takes_no_write(world, column) -> None:
    w = world
    task = _opened(w)
    _exec(w.p, f"UPDATE pm_projects SET {column} = now() WHERE id = CAST(:proj AS uuid)",
          proj=w.s.team["id"])
    send(w, "edited", issue(title="Changed", state="closed", updated=at(1)))
    assert the_task(w).title == task.title and notes(w, task.id) == []


def test_f4_a_rename_keeps_the_row(world) -> None:
    w = world
    _opened(w)
    send(w, "edited", issue(updated=at(1)), name="Acme/Renamed")
    assert stored(w).full_name == "Acme/Renamed" and len(tasks_in(w)) == 1


def test_f4_an_edit_of_an_old_issue_makes_no_task(world) -> None:
    w = world
    opt_in(w)
    for action in ("edited", "labeled", "reopened", "closed"):
        send(w, action, issue(created="2025-01-01T00:00:00Z", updated=at(1)))
    nothing_written(w)


def _vectors_on(w: Any, monkeypatch: Any) -> list[str]:
    """The vector flag and the worker on, a stub door, and the payers seen."""
    from acb_common import _log as log_module
    from gateway.routes.projects import task_vectors

    monkeypatch.setattr(get_settings(), "task_vectors_orgs", w.p.org_a, raising=False)
    monkeypatch.setattr(get_settings(), "job_queue", True, raising=False)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setattr(worker, "_HANDLERS", {})
    monkeypatch.setattr(worker, "prune_hooks", [])
    task_vectors.register_jobs()
    real = log_module.job_member_scope
    payers: list[str] = []

    def _scope(member: str, **kwargs: Any) -> Any:
        payers.append(member)
        return real(member, **kwargs)

    async def _door(texts: list[str], **_: Any) -> Any:
        return [[0.1] * task_vectors.embed_door.EMBED_DIMS for _ in texts]

    monkeypatch.setattr(log_module, "job_member_scope", _scope)
    monkeypatch.setattr(task_vectors.embed_door, "embed", _door)
    return payers


def _drain(w: Any) -> None:
    async def go() -> None:
        async with tenant_engine_scope(g.app_dsn(w.p)):
            await worker.run_org(w.p.org_a, datetime.now(UTC) + timedelta(minutes=1))

    asyncio.run(go())


def _vectors(w: Any) -> list[Any]:
    return g.rows(w.p, "SELECT content_md5, embedding IS NOT NULL AS has_vector "
                       "FROM pm_task_vectors WHERE organization_id = CAST(:o AS uuid)",
                  o=w.p.org_a)


def test_f4_the_vector_job_bills_the_admin_who_opted_in(world, monkeypatch) -> None:
    w = world
    payers = _vectors_on(w, monkeypatch)
    _opened(w)
    _drain(w)
    (first,) = _vectors(w)
    assert first.has_vector and payers == [ADMIN_A]
    send(w, "edited", issue(title="New words", updated=at(1)))
    _drain(w)
    (second,) = _vectors(w)
    assert second.has_vector and second.content_md5 != first.content_md5
    assert payers == [ADMIN_A, ADMIN_A]


def test_f4_a_repo_turned_off_or_of_another_org_pays_nothing(world, monkeypatch) -> None:
    from gateway.routes.projects import task_vectors

    w = world
    payers = _vectors_on(w, monkeypatch)
    task = _opened(w)
    _exec(w.p, "UPDATE pm_github_repos SET issues_enabled = false")
    _drain(w)
    assert payers == [] and [v.has_vector for v in _vectors(w)] == [False]

    async def candidates(org: str) -> Any:
        async with tenant_engine_scope(g.app_dsn(w.p)), tenant_session(org) as db:
            return await task_vectors.read_state(db, org, str(task.id))

    _exec(w.p, "UPDATE pm_github_repos SET issues_enabled = true")
    assert ADMIN_A in asyncio.run(candidates(w.p.org_a))[1]
    assert asyncio.run(candidates(w.p.org_b)) is None


# ── 5. Close and reopen ─────────────────────────────────────────────────────


def test_f5_a_close_notes_once_and_changes_no_status(world) -> None:
    w = world
    task = _opened(w)
    move_to(w, task.id, "todo")
    closed = issue(state="closed", updated=at(1))
    guid = str(uuid.uuid4())
    send(w, "closed", closed, delivery=guid)
    send(w, "closed", closed)
    send(w, "labeled", issue(state="closed", labels=("x",), updated=at(2)))
    w.gh.issues[NAME_A] = [issue(state="closed", labels=("x",), updated=at(2))]
    tick(w)
    assert the_task(w).category == "todo"
    assert notes(w, task.id) == [
        f"The GitHub issue was closed: https://github.com/{NAME_A}/issues/5"]
    assert [n for n, _ in w.events] == ["pm.intake.captured"]


def test_f5_a_label_event_that_shows_the_close_first_notes_once(world) -> None:
    w = world
    task = _opened(w)
    send(w, "labeled", issue(state="closed", updated=at(1)))
    send(w, "closed", issue(state="closed", updated=at(1)))
    assert len(notes(w, task.id)) == 1


def test_f5_a_reopen_moves_a_done_task_once(world) -> None:
    w = world
    task = _opened(w)
    send(w, "closed", issue(state="closed", updated=at(1)))
    move_to(w, task.id, "done")
    w.events.clear()
    reopened = issue(updated=at(2))
    send(w, "reopened", reopened)
    send(w, "reopened", reopened)
    after = the_task(w)
    assert after.category == "todo" and after.completed_at is None
    assert [n for n, _ in w.events] == ["pm.task.updated", "pm.task.status_changed"]
    (move,) = g.rows(w.p, "SELECT created_by, meta FROM pm_activities WHERE task_id = :t "
                          "AND type = 'status_change'", t=task.id)
    assert move.created_by == ACTOR and move.meta["via"] == "github"
    assert notes(w, task.id)[1].startswith("GitHub moved this to To do because")
    assert len(notes(w, task.id)) == 2


def test_f5_a_reopen_that_missed_the_close_still_moves(world) -> None:
    w = world
    task = _opened(w)
    move_to(w, task.id, "done")
    send(w, "reopened", issue(updated=at(2)))
    assert the_task(w).category == "todo"
    # A person closes it again. A second event of that second moves nothing.
    move_to(w, task.id, "done")
    send(w, "labeled", issue(labels=("x",), updated=at(2)))
    assert the_task(w).category == "done"


def test_f5_the_reconcile_sees_a_reopen(world) -> None:
    w = world
    task = _opened(w)
    send(w, "closed", issue(state="closed", updated=at(1)))
    move_to(w, task.id, "done")
    w.gh.issues[NAME_A] = [issue(updated=at(2))]
    tick(w)
    send(w, "reopened", issue(updated=at(2)))
    assert the_task(w).category == "todo"
    assert len(notes(w, task.id)) == 2, "one close line and one move line"


@pytest.mark.parametrize("category", ["triage", "todo", "cancelled"])
def test_f5_a_reopen_of_a_task_that_is_not_done_gets_a_note(world, category) -> None:
    w = world
    task = _opened(w)
    send(w, "closed", issue(state="closed", updated=at(1)))
    if category == "cancelled":
        _exec(w.p, "INSERT INTO pm_task_statuses (organization_id, project_id, name, "
                   "category, position) VALUES (CAST(:o AS uuid), CAST(:proj AS uuid), "
                   "'Cancelled', 'cancelled', 90) ON CONFLICT DO NOTHING",
              o=w.p.org_a, proj=w.s.space["id"])
        _exec(w.p, "UPDATE pm_tasks SET status_id = (SELECT id FROM pm_task_statuses "
                   "WHERE project_id = CAST(:proj AS uuid) AND category = 'cancelled' "
                   "LIMIT 1) WHERE id = :t", proj=w.s.space["id"], t=task.id)
    elif category == "todo":
        move_to(w, task.id, "todo")
    send(w, "reopened", issue(updated=at(2)))
    assert the_task(w).category == category
    assert notes(w, task.id)[-1] == (
        f"The GitHub issue was reopened: https://github.com/{NAME_A}/issues/5")


# ── 6. The reconcile ────────────────────────────────────────────────────────


def test_f6_the_reconcile_creates_only_for_a_new_open_issue(world) -> None:
    w = world
    opt_in(w)
    old = issue(1, created="2026-10-01T00:00:00Z", updated=at(1))
    closed = issue(2, state="closed", updated=at(2))
    pull = dict(SAMPLE["pull_request_item"], updated_at=at(3))
    new = issue(4, updated=at(4))
    w.gh.issues[NAME_A] = [old, closed, pull, new]
    result = tick(w)
    assert result.issues_created == 1
    assert [r.issue_number for r in rows(w)] == [4]
    assert [t.title for t in tasks_in(w)] == [new["title"]]
    assert stored(w).cursor_at == _time(at(4))
    assert [n for n, _ in w.events] == ["pm.intake.captured"]
    # The next tick reads from the cursor, and changes nothing.
    assert tick(w).issues_created == 0
    assert len(tasks_in(w)) == 1 and notes(w, the_task(w).id) == []


def test_f6_the_cursor_never_moves_back(world) -> None:
    w = world
    opt_in(w)
    w.gh.issues[NAME_A] = [issue(4, updated=at(4))]
    tick(w)
    w.gh.issues[NAME_A] = []
    tick(w)
    assert stored(w).cursor_at == _time(at(4))


def test_f6_the_cap_holds_both_paths_and_the_cursor(world) -> None:
    w = world
    opt_in(w)
    w.gh.issues[NAME_A] = [issue(7, updated=at(1))]
    tick(w)
    _exec(w.p, "INSERT INTO pm_github_issues (organization_id, repo_id, issue_number, "
               "issue_updated_at, state, seen_hash, written_hash) "
               "SELECT CAST(:o AS uuid), :r, 1000 + n, now(), 'open', 'x', 'x' "
               "FROM generate_series(1, 98) n", o=w.p.org_a, r=REPO_A)
    # 99 rows in the window. One more fits.
    changed = issue(7, title="Changed", updated=at(4))
    w.gh.issues[NAME_A] = [issue(8, updated=at(2)), issue(9, updated=at(3)), changed]
    send(w, "opened", issue(8, updated=at(2)))
    assert len(tasks_in(w)) == 2
    send(w, "opened", issue(9, updated=at(3)))
    assert len(tasks_in(w)) == 2, "the webhook path is capped"
    result = tick(w)
    assert result.issues_created == 0, "the reconcile path is capped"
    assert len(tasks_in(w)) == 2
    assert 9 not in [r.issue_number for r in rows(w)], "a capped issue leaves no row"
    assert tasks_in(w)[0].title == "Changed", "an update after the capped issue applies"
    assert stored(w).cursor_at == _time(at(2)), "the cursor stops before issue 9"
    _exec(w.p, "UPDATE pm_github_issues SET created_at = now() - interval '25 hours'")
    assert tick(w).issues_created == 1
    assert len(tasks_in(w)) == 3 and stored(w).cursor_at == _time(at(4))


def test_f6_one_hundred_new_tasks_in_one_day_and_the_pages(world) -> None:
    w = world
    opt_in(w)
    w.gh.issues[NAME_A] = [issue(n, updated=at(n // 60, n % 60)) for n in range(1, 121)]
    result = tick(w)
    assert result.issues_created == 100 and len(tasks_in(w)) == 100
    assert stored(w).cursor_at == _time(at(1, 40))


def test_f6_more_issues_of_one_second_than_a_page(world) -> None:
    w = world
    opt_in(w)
    w.gh.issues[NAME_A] = [issue(n, updated=at(1)) for n in range(1, 61)]
    assert tick(w).issues_created == 60
    assert stored(w).cursor_at == _time(at(1))


def test_f6_a_too_large_page_takes_a_smaller_one(world) -> None:
    w = world
    opt_in(w)
    w.gh.too_large_over = 1
    w.gh.issues[NAME_A] = [issue(1, updated=at(1)), issue(2, updated=at(2))]
    assert tick(w).issues_created == 2


def test_f6_no_session_is_open_during_a_github_call(world) -> None:
    w = world
    opt_in(w)
    opt_in(w, repo=REPO_A2, name="Acme/OldName")
    w.gh.issues[NAME_A] = [issue()]
    w.gh.issues[NAME_A2] = [issue(2)]
    assert tick(w).issues_created == 2
    assert w.gh.open_at_call and set(w.gh.open_at_call) == {0}, w.gh.open_at_call
    assert stored(w, REPO_A2).full_name == NAME_A2, "the list gives the new name"
    assert "/repos/Acme/OldName/issues" not in w.gh.requests


def test_f6_a_repo_that_the_installation_dropped_is_not_read(world) -> None:
    w = world
    opt_in(w)
    w.gh.repos[INSTALL_A] = [(REPO_A2, NAME_A)]  # another repo now holds the name
    w.gh.issues[NAME_A] = [issue()]
    tick(w)
    assert w.gh.issue_reads() == [] and tasks_in(w) == []


def test_f6_a_rate_limit_stops_the_org_tick(world) -> None:
    w = world
    opt_in(w)
    opt_in(w, repo=REPO_A2, name=NAME_A2)
    w.gh.rate_limited = True
    result = tick(w)
    assert result.rate_limited is True and len(w.gh.issue_reads()) == 1
    assert stored(w).cursor_at is None


def test_f6_one_bad_issue_holds_the_cursor_and_hides_no_other(world, monkeypatch) -> None:
    from gateway import github_issues

    w = world
    opt_in(w)
    real = github_issues.capture_task_in

    async def _fail_on_two(db: Any, **kwargs: Any) -> Any:
        if kwargs["source_ref"].endswith("#2"):
            raise RuntimeError("boom")
        return await real(db, **kwargs)

    monkeypatch.setattr(github_issues, "capture_task_in", _fail_on_two)
    w.gh.issues[NAME_A] = [issue(n, updated=at(n)) for n in (1, 2, 3)]
    assert tick(w).issues_created == 2
    assert [r.issue_number for r in rows(w)] == [1, 3], "the claim of #2 rolled back"
    assert stored(w).cursor_at == _time(at(1))


# ── 7. The opt-in ───────────────────────────────────────────────────────────


def route(
    w: Any, who: Any, method: str, path: str, body: Any = None, *,
    connect: Any = None, routers: list[Any] | None = None,
) -> Any:
    if routers is None:
        from gateway.routes.github import connect as module

        routers = [(connect or module).router]
    return asyncio.run(g.call(w.p, who, routers, method, path,
                              real_client=REAL_CLIENT, body=body))


def put(w: Any, body: dict, *, who: str = ADMIN_A, repo: int = REPO_A,
        org: str | None = None, manage: bool = True) -> Any:
    return route(w, g.user(who, org or w.p.org_a, manage=manage), "PUT",
                 f"/integrations/github/app/repos/{repo}", body)


def _repo_count(w: Any) -> int:
    return int(g.scalar(w.p, "SELECT count(*) FROM pm_github_repos"))


def test_f7_a_member_without_manage_is_refused(world) -> None:
    w = world
    resp = put(w, {"issues_enabled": True, "intake_project_id": w.s.team["id"]},
               manage=False)
    assert resp.status_code == 403, resp.text
    listed = route(w, g.user(ADMIN_A, w.p.org_a, manage=False), "GET",
                   "/integrations/github/app/repos")
    assert listed.status_code == 403
    assert _repo_count(w) == 0 and w.gh.requests == []


@pytest.mark.parametrize("repo", [REPO_B, 5])
def test_f7_a_repo_the_installation_does_not_list_is_404(world, repo) -> None:
    w = world
    resp = put(w, {"issues_enabled": True, "intake_project_id": w.s.team["id"]}, repo=repo)
    assert resp.status_code == 404 and resp.json()["detail"] == "Repository not found"
    assert _repo_count(w) == 0 and w.audits == []


@pytest.mark.parametrize("which", ["hidden", "team_b", "random", "bad"])
def test_f7_a_project_the_caller_cannot_open_is_404(world, which) -> None:
    w = world
    target = {"hidden": w.s.hidden["id"], "team_b": w.s.team_b["id"],
              "random": str(uuid.uuid4()), "bad": "not-a-uuid"}[which]
    resp = put(w, {"issues_enabled": True, "intake_project_id": target})
    assert resp.status_code == 404, resp.text
    assert resp.json()["detail"] == "Project not found"
    assert _repo_count(w) == 0


@pytest.mark.parametrize("case", ["space", "archived", "personal", "none"])
def test_f7_a_project_that_takes_no_task_is_422(world, case) -> None:
    w = world
    target: str | None = w.s.team["id"]
    if case == "space":
        target = w.s.space["id"]
    elif case == "none":
        target = None
    else:
        sql = ("archived_at = now()" if case == "archived"
               else "personal_owner = 'admin-a@sf7-r8.test'")
        _exec(w.p, f"UPDATE pm_projects SET {sql} WHERE id = CAST(:proj AS uuid)", proj=target)
    resp = put(w, {"issues_enabled": True, "intake_project_id": target})
    assert resp.status_code == 422, resp.text
    assert _repo_count(w) == 0


def test_f7_the_body_names_no_org(world) -> None:
    w = world
    resp = put(w, {"issues_enabled": False, "organization_id": w.p.org_b})
    assert resp.status_code == 422 and _repo_count(w) == 0


def test_f7_turn_on_off_and_on_again(world) -> None:
    w = world
    body = {"issues_enabled": True, "intake_project_id": w.s.team["id"]}
    resp = put(w, body)
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert (out["issues_enabled"], out["enabled_by"], out["intake_project_id"]) == (
        True, ADMIN_A, w.s.team["id"])
    first = stored(w)
    assert (first.full_name, first.installation_id) == (NAME_A, INSTALL_A)
    assert [(a[0], a[1], a[2]["action"]) for a in w.audits] == [
        (w.p.org_a, "github", "github.repo.issues_set")]
    # A save while on keeps the opt-in time and the admin.
    _member_of(w.p, ADMIN_A2, w.p.org_a)
    _exec(w.p, "UPDATE pm_github_repos SET cursor_at = now()")
    put(w, {"issues_enabled": True, "intake_project_id": w.s.queue["id"]})
    same = stored(w)
    assert (same.enabled_at, same.enabled_by) == (first.enabled_at, ADMIN_A)
    assert str(same.intake_project_id) == w.s.queue["id"] and same.cursor_at is not None
    off = put(w, {"issues_enabled": False}).json()
    assert off["issues_enabled"] is False and off["enabled_at"] is None
    assert str(stored(w).intake_project_id) == w.s.queue["id"]
    send(w, "opened", issue(created="2027-01-01T00:00:00Z"))
    assert rows(w) == []
    assert put(w, {"issues_enabled": True}).status_code == 200
    again = stored(w)
    assert again.enabled_at > first.enabled_at and again.cursor_at is None
    assert str(again.intake_project_id) == w.s.queue["id"]
    assert len(w.audits) == 4


def test_f7_a_turned_on_repo_takes_issues_end_to_end(world) -> None:
    w = world
    assert put(w, {"issues_enabled": True,
                   "intake_project_id": w.s.team["id"]}).status_code == 200
    send(w, "opened", issue(created="2027-01-01T00:00:00Z"))
    assert len(tasks_in(w)) == 1


def test_f7_a_linked_repo_takes_the_linked_project(world) -> None:
    w = world
    opt_in(w, enabled=False, intake=None, linked=w.s.queue["id"])
    resp = put(w, {"issues_enabled": True})
    assert resp.status_code == 200, resp.text
    assert str(stored(w).intake_project_id) == w.s.queue["id"]
    assert str(stored(w).linked_project_id) == w.s.queue["id"], "the link is not written"


def test_f7_a_hidden_stored_project_reads_as_none(world) -> None:
    w = world
    opt_in(w, enabled=False, intake=None, linked=w.s.hidden["id"])
    resp = put(w, {"issues_enabled": True})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Pick an intake project."


def test_f7_the_list_merges_the_settings_and_suggests(world) -> None:
    w = world
    opt_in(w, linked=w.s.queue["id"])
    opt_in(w, repo=REPO_A2, name=NAME_A2, intake=w.s.hidden["id"],
           linked=w.s.hidden["id"])
    resp = route(w, g.user(ADMIN_A, w.p.org_a), "GET", "/integrations/github/app/repos")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["connected"] is True
    gadgets, widgets = body["repositories"]
    assert [r["full_name"] for r in body["repositories"]] == [NAME_A2, NAME_A]
    assert widgets["issues_enabled"] is True
    assert widgets["intake_project_id"] == w.s.team["id"]
    assert widgets["linked_project_id"] == w.s.queue["id"]
    suggested = widgets["suggested_intake_project_ids"]
    assert suggested[0] == w.s.queue["id"], "the linked project is first"
    assert w.s.team["id"] in suggested
    assert w.s.hidden["id"] not in suggested and w.s.space["id"] not in suggested
    assert w.s.team_b["id"] not in suggested
    # A project that the caller cannot open shows nowhere.
    assert (gadgets["intake_project_id"], gadgets["linked_project_id"]) == (None, None)
    assert w.s.hidden["id"] not in resp.text
    other = route(w, g.user(ADMIN_A2, w.p.org_a), "GET", "/integrations/github/app/repos")
    assert w.s.ticket and other.json()["repositories"][1]["linked_project_id"] is None
    assert other.json()["repositories"][1]["suggested_intake_project_ids"] == []


def test_f7_each_org_sees_its_own_list_and_no_installation_is_not_connected(world) -> None:
    w = world
    opt_in(w)
    resp = route(w, g.user(ADMIN_B, w.p.org_b), "GET", "/integrations/github/app/repos")
    (only,) = resp.json()["repositories"]
    assert (only["repo_id"], only["issues_enabled"]) == (REPO_B, False)
    g.clear_github(w.p)
    resp = route(w, g.user(ADMIN_B, w.p.org_b), "GET", "/integrations/github/app/repos")
    assert resp.json() == {"connected": False, "repositories": []}
    assert put(w, {"issues_enabled": False}).status_code == 404
