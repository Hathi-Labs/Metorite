"""H-444 gap 4 (task 4692): a dispatched run reads only its task and its tree.

Spec: ``project-docs/specs/project_management_app.md`` §6.4, gap 4. The owner
chose the rule on 2026-12-01 (answer 88bdf55e, §9.12.10): a dispatched run
reads only the assigned task and the project tree of that task. It reads no
personal project of the assigner, and no task that an email grant alone
shows.

The sink ``agent_dispatch._run_and_record`` binds the task beside the agent
(``run_agent_scope(agent, task_id)``), so each internal call of the run sends
``X-Run-Task``. Branch 1a of the REAL ``acb_auth.deps.get_current_user`` sets
``UserContext.run_task``. ``core.resolve_visibility`` then gives the run the
``AgentScope`` of :func:`core.run_scope`, and ``core._narrow_for_agent``
narrows each read. The personal lens ANDs ``core.run_reach``.

No stand-in replaces the auth dependency. The rows are real rows on the H3
rehearsal's phase-4 catalog, read and written as its NOSUPERUSER NOBYPASSRLS
role (R8).

The world, in org B:

* tree 1: root ``R1`` (no grant), with ``P1`` and ``P2`` under it (an ``org``
  grant each) and ``E`` under it (a grant to the assigner's address only).
  ``X`` (the run's task) and ``Y`` are in ``P1``, ``Z`` is in ``P2``, and
  ``V`` is in ``E``;
* tree 2: root ``R2`` (an ``org`` grant), with ``W``;
* the assigner's personal root ``PP``, with ``X2`` and ``Q``;
* root ``R3`` (no grant), with ``H``. The assigner does not see it;
* the personal root of a member with ``data:org:read``, with ``XA`` and
  ``QA``. No email rule applies to that member, so only the personal rule
  keeps ``QA`` out of the run.

Mutations this suite catches (R7):

* ``run_scope`` keeps personal projects (``include_personal=True``): (a);
* ``run_scope`` keeps email grants (``email_grants=True``): (b);
* ``run_scope`` pins no tree: (c) and (d);
* ``run_scope`` returns no scope when the task is missing: (e);
* the personal lens does not AND ``run_reach``: (f);
* the sink does not call ``run_check``: (g);
* the sink binds no task: the second half of (g);
* the narrowing applies to a call with no ``run_agent``: (h);
* branch 2 reads ``X-Run-Agent`` and ``X-Run-Task``: (i).

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_agent_dispatch_reach_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

import httpx
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_projects_agent_dispatch_run import _settle

pytestmark = _DB_GATE

INTERNAL = "h444-gap4-internal-token"
DOMAIN = "reach.test"
ASSIGNER = f"gap4-assigner@{DOMAIN}"
DENIED = f"gap4-denied@{DOMAIN}"
ADMIN = f"gap4-admin@{DOMAIN}"
AGENT = "projects-assistant"
GATEWAY = "http://gateway.test"

# The header names, as literals: the suite must import on a tree without
# them, so the temporary revert of R7 runs.
RUN_AGENT_HEADER = "X-Run-Agent"
RUN_TASK_HEADER = "X-Run-Task"


# ── The world ───────────────────────────────────────────────────────────────


def _one(cat: Any, org: str, sql: str, **params: Any) -> Any:
    """One admin write with the tenant GUC set. Returns the first column."""
    with cat.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
        row = c.execute(text(sql), params).first()
    return row[0] if row is not None else None


def _member(p: Any, org: str, email: str, slug: str, perms: tuple[str, ...]) -> None:
    """A real member of *org*, with a role that holds *perms*."""
    identity = _one(p, org, "INSERT INTO user_identity (email, display_name) "
                    "VALUES (:e, :e) RETURNING id", e=email)
    _one(p, org, "INSERT INTO org_membership (organization_id, user_id, status) "
         "VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active') RETURNING user_id",
         o=org, u=str(identity))
    app_user = _one(p, org, "INSERT INTO app_user (email, display_name, "
                    "organization_id, status) VALUES (:e, :e, CAST(:o AS uuid), "
                    "'active') RETURNING id", e=email, o=org)
    role = _one(p, org, "INSERT INTO org_role (organization_id, slug, display_name) "
                "VALUES (CAST(:o AS uuid), :s, :s) RETURNING id", o=org, s=slug)
    for perm in perms:
        _one(p, org, "INSERT INTO org_role_permission (role_id, permission) VALUES "
             "(CAST(:r AS uuid), :perm) RETURNING role_id", r=str(role), perm=perm)
    _one(p, org, "INSERT INTO user_role (user_id, role_id) VALUES (CAST(:u AS uuid), "
         "CAST(:r AS uuid)) RETURNING user_id", u=str(app_user), r=str(role))


def _project(p: Any, org: str, name: str, *, parent: str | None = None,
             personal: str | None = None) -> str:
    pid = str(uuid.uuid4())
    _one(p, org, "INSERT INTO pm_projects (id, organization_id, name, source, "
         "created_by, owns_statuses, parent_project_id, personal_owner) VALUES "
         "(CAST(:p AS uuid), CAST(:o AS uuid), :n, 'manual', :me, :owns, "
         "CAST(:parent AS uuid), :personal) RETURNING id",
         p=pid, o=org, n=name, me=ASSIGNER, owns=parent is None, parent=parent,
         personal=personal)
    return pid


def _status(p: Any, org: str, root: str) -> str:
    sid = str(uuid.uuid4())
    _one(p, org, "INSERT INTO pm_task_statuses (id, project_id, name, position, "
         "category, is_default) VALUES (CAST(:s AS uuid), CAST(:p AS uuid), "
         "'To do', 1, 'todo', true) RETURNING id", s=sid, p=root)
    return sid


def _grant(p: Any, org: str, project: str, subject: str) -> None:
    _one(p, org, "INSERT INTO pm_project_grants (id, project_id, organization_id, "
         "subject, created_by) VALUES (CAST(:g AS uuid), CAST(:p AS uuid), "
         "CAST(:o AS uuid), :s, :me) RETURNING id",
         g=str(uuid.uuid4()), p=project, o=org, s=subject, me=ASSIGNER)


_NUMBER = iter(range(100, 10_000))


def _task(p: Any, org: str, project: str, root: str, status: str, title: str,
          *, assignee: str | None = None) -> str:
    tid = str(uuid.uuid4())
    _one(p, org, "INSERT INTO pm_tasks (id, organization_id, project_id, "
         "root_project_id, status_id, title, source, created_by, task_number) "
         "VALUES (CAST(:t AS uuid), CAST(:o AS uuid), CAST(:p AS uuid), "
         "CAST(:r AS uuid), CAST(:s AS uuid), :ti, 'manual', :me, :n) RETURNING id",
         t=tid, o=org, p=project, r=root, s=status, ti=title, me=ASSIGNER,
         n=next(_NUMBER))
    if assignee:
        _one(p, org, "INSERT INTO pm_task_assignees (organization_id, task_id, "
             "assignee, assigned_by) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), "
             ":e, :e) RETURNING task_id", o=org, t=tid, e=assignee)
    return tid


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    """The members and the three trees of the module docstring."""
    p, org = promoted, promoted.org_b
    _member(p, org, ASSIGNER, "gap4-assigner",
            ("feature:projects", "feature:tasks", "agents:run:*"))
    _member(p, org, DENIED, "gap4-denied", ("feature:projects",))
    _member(p, org, ADMIN, "gap4-admin",
            ("feature:projects", "agents:run:*", "data:org:read"))

    r1 = _project(p, org, "Tree one")
    s1 = _status(p, org, r1)
    p1 = _project(p, org, "Tree one, part one", parent=r1)
    p2 = _project(p, org, "Tree one, part two", parent=r1)
    e = _project(p, org, "Tree one, shared to the assigner", parent=r1)
    for project in (p1, p2):
        _grant(p, org, project, "org")
    _grant(p, org, e, ASSIGNER)

    r2 = _project(p, org, "Tree two")
    s2 = _status(p, org, r2)
    _grant(p, org, r2, "org")

    pp = _project(p, org, "Assigner's own", personal=ASSIGNER)
    s3 = _status(p, org, pp)
    _grant(p, org, pp, ASSIGNER)

    r3 = _project(p, org, "Tree three")
    s4 = _status(p, org, r3)

    pa = _project(p, org, "Admin's own", personal=ADMIN)
    s5 = _status(p, org, pa)
    _grant(p, org, pa, ADMIN)

    t = SimpleNamespace(
        promoted=p, org=org, url=p.app_url.render_as_string(hide_password=False),
        x=_task(p, org, p1, r1, s1, "Run task", assignee=ASSIGNER),
        y=_task(p, org, p1, r1, s1, "Sibling in part one", assignee=ASSIGNER),
        z=_task(p, org, p2, r1, s1, "Sibling in part two"),
        v=_task(p, org, e, r1, s1, "Shown by an email grant", assignee=ASSIGNER),
        w=_task(p, org, r2, r2, s2, "Other tree", assignee=ASSIGNER),
        x2=_task(p, org, pp, pp, s3, "Personal run task"),
        q=_task(p, org, pp, pp, s3, "Personal sibling"),
        h=_task(p, org, r3, r3, s4, "Hidden from the assigner"),
        # The admin's personal tree. Not in `all`: the assigner never sees it.
        xa=_task(p, org, pa, pa, s5, "Admin's personal run task"),
        qa=_task(p, org, pa, pa, s5, "Admin's personal sibling"),
    )
    t.all = {t.x, t.y, t.z, t.v, t.w, t.x2, t.q, t.h}
    t.p1, t.r2 = p1, r2
    # Fix round 2 (D3): a task in reach (P2) whose parent is V, which only an
    # email grant shows. Not in `all`, so the exact sets above stay as they are.
    t.c = _task(p, org, p2, r1, s1, "Child of the shared task", assignee=ASSIGNER)
    _one(p, org, "UPDATE pm_tasks SET parent_task_id = CAST(:v AS uuid) "
         "WHERE id = CAST(:c AS uuid) RETURNING id", v=t.v, c=t.c)
    # Fix round 3: an open decision on W for the assigner. A route that lists
    # the assigner's decisions shows W's title. No allowed route may.
    _one(p, org, "INSERT INTO pm_decisions (organization_id, subject_kind, "
         "subject_id, decider, options, question, asked_by) VALUES "
         "(CAST(:o AS uuid), 'task', CAST(:t AS uuid), :d, "
         "CAST(:opts AS jsonb), 'Ship the other tree?', :a) RETURNING id",
         o=org, t=t.w, d=ASSIGNER, a=DENIED,
         opts='[{"key": "yes", "label": "Yes"}, {"key": "no", "label": "No"}]')

    # Fix round 1: the reads outside the seam. The assigner leads P1 (in the
    # run's tree) and R2 (another tree). The overlay holds a context and one
    # timed block on X (in reach) and on W (out of reach).
    for project in (p1, r2):
        _one(p, org, "UPDATE pm_projects SET lead = :e WHERE id = CAST(:p AS uuid) "
             "RETURNING id", e=ASSIGNER, p=project)
    for task, context in ((t.x, "@in-reach"), (t.w, "@other-tree")):
        _one(p, org, "INSERT INTO pm_task_personal (task_id, member_email, "
             "organization_id, context, scheduled_start, scheduled_end, "
             "actual_start, actual_end) VALUES (CAST(:t AS uuid), :e, "
             "CAST(:o AS uuid), :c, now() - interval '3 hours', "
             "now() - interval '2 hours', now() - interval '3 hours', "
             "now() - interval '1 hour') RETURNING task_id",
             t=task, e=ASSIGNER, o=org, c=context)
    return t


# ── The real gateway, behind the real auth ─────────────────────────────────


def _gateway_app() -> Any:
    from acb_auth import require_authenticated
    from fastapi import FastAPI
    from gateway.routes.projects import router
    from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES

    # H-444 gap 4: the gate of the real app, with its allowlist.
    app = FastAPI(dependencies=[require_authenticated(
        public=frozenset(), run_allowed=RUN_ALLOWED_ROUTES)])
    app.include_router(router)
    return app


@pytest.fixture
def armed(monkeypatch, world):
    """The real auth seam, armed, and the dispatch flag on."""
    from acb_auth import access as access_module
    from acb_auth.access import invalidate as invalidate_access

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.setenv("PROJECTS_AGENT_DISPATCH", "1")
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    try:
        yield SimpleNamespace(w=world, app=_gateway_app())
    finally:
        invalidate_access()


async def _send(app: Any, method: str, path: str, headers: Any,
                params: dict[str, Any] | None = None) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=GATEWAY,
    ) as c:
        return await c.request(method, path, headers=headers, params=params)


def _get(armed: Any, path: str, headers: Any,
         params: dict[str, Any] | None = None) -> httpx.Response:
    """One GET of the real gateway, with *headers* only."""

    async def scoped() -> httpx.Response:
        async with tenant_engine_scope(armed.w.url):
            return await asyncio.create_task(_send(armed.app, "GET", path, headers, params))

    return asyncio.run(scoped())


def _member_headers(email: str = ASSIGNER) -> dict[str, str]:
    """The BFF's headers: the bearer and the member."""
    return {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": email}


def _run(task: str | None, email: str = ASSIGNER) -> dict[str, str]:
    """The headers of a call of a dispatched run, as ``internal_auth_headers``
    sends them inside ``run_agent_scope(AGENT, task)``."""
    out = {**_member_headers(email), RUN_AGENT_HEADER: AGENT}
    if task is not None:
        out[RUN_TASK_HEADER] = task
    return out


def _reads(armed: Any, headers: Any, ids: set[str]) -> set[str]:
    """The ids of *ids* that ``GET /projects/tasks/{id}`` answers 200."""
    seen: set[str] = set()
    for tid in ids:
        r = _get(armed, f"/projects/tasks/{tid}", headers)
        assert r.status_code in (200, 404), (tid, r.status_code, r.text)
        if r.status_code == 200:
            seen.add(tid)
    return seen


def _listed(armed: Any, headers: Any) -> set[str]:
    """The ids of the world that ``GET /projects/tasks`` lists."""
    r = _get(armed, "/projects/tasks", headers, {"page_size": 100})
    assert r.status_code == 200, r.text
    return {str(row["id"]) for row in r.json()["rows"]} & armed.w.all


def _inbox(armed: Any, headers: Any) -> set[str]:
    """The ids of the world on ``GET /projects/my/inbox``."""
    r = _get(armed, "/projects/my/inbox", headers,
             {"include_deferred": "true", "page_size": 100})
    assert r.status_code == 200, r.text
    return {str(row["id"]) for row in r.json()["rows"]} & armed.w.all


# ── (a) No personal project of the assigner ─────────────────────────────────


def test_a_run_cannot_read_the_assigners_personal_task(armed, app_engine) -> None:  # noqa: F811
    """The run's task is in the assigner's personal tree. The run reads that
    task, and not its sibling there. The assigner reads both. The same holds
    for a member with ``data:org:read``, whom the email rule does not
    narrow."""
    w = armed.w
    assert _reads(armed, _member_headers(), {w.x2, w.q}) == {w.x2, w.q}
    assert _reads(armed, _run(w.x2), {w.x2, w.q}) == {w.x2}
    assert _listed(armed, _run(w.x2)) == {w.x2}

    assert _reads(armed, _member_headers(ADMIN), {w.xa, w.qa}) == {w.xa, w.qa}
    assert _reads(armed, _run(w.xa, ADMIN), {w.xa, w.qa}) == {w.xa}


# ── (b) No task that an email grant alone shows ─────────────────────────────


def test_a_run_cannot_read_a_task_that_only_an_email_grant_shows(armed, app_engine) -> None:  # noqa: F811
    """``V`` is in the run's own tree, under a grant to the assigner's address
    only. The assigner reads it. The run does not."""
    w = armed.w
    assert _reads(armed, _member_headers(), {w.v}) == {w.v}
    assert _reads(armed, _run(w.x), {w.v}) == set()


def test_with_members_on_a_grant_to_the_assigner_counts(armed, app_engine, monkeypatch) -> None:  # noqa: F811
    """Q-PJM-1 (WS-64 PJM-5). While ``PROJECT_MEMBERS_ORGS`` holds the org, a
    grant names a person in most projects. So the run reads ``V`` too. It still
    reads no personal task and no other tree."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "project_members_orgs", "*")
    w = armed.w
    assert _reads(armed, _run(w.x), w.all) == {w.x, w.y, w.z, w.v}
    assert _reads(armed, _run(w.x2), {w.x2, w.q, w.v}) == {w.x2}


# ── (c) No other tree ───────────────────────────────────────────────────────


def test_a_run_cannot_read_a_task_in_another_tree(armed, app_engine) -> None:  # noqa: F811
    """``W`` is in tree two, under an ``org`` grant. The assigner reads it.
    The run of a task in tree one does not."""
    w = armed.w
    assert _reads(armed, _member_headers(), {w.w}) == {w.w}
    assert _reads(armed, _run(w.x), {w.w}) == set()


# ── (d) Its own task and its tree ───────────────────────────────────────────


def test_a_run_reads_its_task_and_the_rest_of_its_tree(armed, app_engine) -> None:  # noqa: F811
    """The run reads ``X``, ``Y`` (same project) and ``Z`` (another project
    of the same tree). Its list holds those three and nothing else."""
    w = armed.w
    tree = {w.x, w.y, w.z}
    assert _reads(armed, _run(w.x), w.all) == tree
    assert _listed(armed, _run(w.x)) == tree
    # The member's own list is wider, so the narrowing is the run's.
    assert _listed(armed, _member_headers()) == w.all - {w.h}


# ── (e) Fail closed ─────────────────────────────────────────────────────────


def test_a_run_with_no_task_or_a_task_out_of_sight_reads_nothing(armed, app_engine) -> None:  # noqa: F811
    """No ``X-Run-Task``, a task the assigner cannot see, a task that does
    not exist, and a value that is not a UUID: each run reads nothing."""
    w = armed.w
    for task in (None, w.h, str(uuid.uuid4()), "not-a-uuid", "{" + w.x + "}"):
        headers = _run(task)
        assert _reads(armed, headers, w.all) == set(), task
        assert _listed(armed, headers) == set(), task
        assert _inbox(armed, headers) == set(), task


# ── (f) The personal lens ───────────────────────────────────────────────────


def test_the_my_tasks_lens_of_a_run_is_narrowed_the_same_way(armed, app_engine) -> None:  # noqa: F811
    """The assigner's inbox holds the tasks assigned to them and their
    personal tasks. The run's inbox holds only the ones in its reach. The
    single read, the personal project and the areas follow the same rule."""
    w = armed.w
    assert {w.x, w.y, w.v, w.w, w.x2, w.q} <= _inbox(armed, _member_headers())
    assert _inbox(armed, _run(w.x)) == {w.x, w.y}

    assert _get(armed, f"/projects/my/tasks/{w.w}", _member_headers()).status_code == 200
    assert _get(armed, f"/projects/my/tasks/{w.w}", _run(w.x)).status_code == 404
    assert _get(armed, f"/projects/my/tasks/{w.y}", _run(w.x)).status_code == 200
    assert _get(armed, f"/projects/my/tasks/{w.q}/lanes", _run(w.x)).status_code == 404

    assert _get(armed, "/projects/my/project", _member_headers()).status_code == 200
    assert _get(armed, "/projects/my/project", _run(w.x)).status_code == 404
    r = _get(armed, "/projects/my/areas", _run(w.x))
    assert (r.status_code, r.json()["total"]) == (200, 0), r.text


# ── (g) The run permission, in the sink ─────────────────────────────────────


def _timeline(w: Any, task: str) -> list[Any]:
    with w.promoted.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT body, meta FROM pm_activities WHERE task_id = CAST(:t AS uuid) "
            "AND type = 'agent_run' ORDER BY created_at, seq"), {"t": task}))


def _dispatch(armed: Any, task: str, member: str) -> None:
    """``pm.task.assigned`` from *member*, through the real sink."""
    from gateway.routes.projects import agent_dispatch

    event = {
        "task_id": task, "assignees": [f"agent:{AGENT}"],
        "organization_id": armed.w.org, agent_dispatch.MEMBER_KEY: member,
    }

    async def go() -> None:
        async with tenant_engine_scope(armed.w.url):
            # The sink that `main.py` registers.
            await agent_dispatch.on_event("projects", "pm.task.assigned", event)
            await _settle()

    asyncio.run(go())


def test_an_assigner_who_may_not_run_the_agent_gets_no_run(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """The denied member holds no ``agents:run:<name>``. The sink starts no
    run, writes one ``refused`` row and logs a WARNING. The assigner, who
    holds it, gets a run, and each read of that run carries its task: it
    reads its sibling and not the other tree."""
    from acb_common.settings import internal_auth_headers
    from orchestrator import executor
    from structlog.testing import capture_logs

    w = armed.w
    runs: list[tuple[str, int, int]] = []

    async def run(agent: str, payload: dict[str, Any], **kw: Any) -> dict[str, Any]:
        headers = {**internal_auth_headers(), "X-User-Email": kw["session_user"]}
        sibling = await _send(armed.app, "GET", f"/projects/tasks/{w.y}", headers)
        other = await _send(armed.app, "GET", f"/projects/tasks/{w.w}", headers)
        runs.append((kw["session_user"], sibling.status_code, other.status_code))
        return {"answer": "done"}

    monkeypatch.setattr(executor, "run_agent", run)
    with capture_logs() as logs:
        _dispatch(armed, w.z, DENIED)
    assert runs == []
    rows = [(dict(r.meta).get("state"), r.body) for r in _timeline(w, w.z)]
    # The check runs before the "started" row, so a refusal writes one row.
    assert [s for s, _ in rows] == ["refused"], rows
    assert f"agents:run:{AGENT}" in rows[-1][1]
    refused = [e for e in logs if e["event"] == "projects.agent_dispatch_not_permitted"]
    assert refused and refused[0]["log_level"] == "warning", logs
    # A refused agent takes no slot of gap 1's cap: no ledger row.
    assert _ledger(w, w.z) == []

    _dispatch(armed, w.x, ASSIGNER)
    assert runs == [(ASSIGNER, 200, 404)], runs


# ── (h) A run that is not a dispatch ───────────────────────────────────────


def test_a_run_that_is_not_a_dispatch_is_unchanged(armed, app_engine) -> None:  # noqa: F811
    """A chat run binds no ``RUN_AGENT``. Its calls send neither header, and
    it reads what the assigner reads."""
    from acb_common.settings import internal_auth_headers

    w = armed.w
    headers = {**internal_auth_headers(), "X-User-Email": ASSIGNER}
    assert set(headers) == {"Authorization", "X-User-Email"}
    assert _reads(armed, headers, w.all) == w.all - {w.h}
    assert {w.x, w.y, w.v, w.w, w.x2, w.q} <= _inbox(armed, headers)


# ── (i) The task header counts only with the bearer and the agent ──────────


def test_the_task_header_counts_only_with_the_bearer_and_a_valid_agent(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """With a wrong bearer, the request resolves the assigner through branch
    2 (the escape hatch is on). ``X-Run-Agent`` and ``X-Run-Task`` change
    nothing there. With the bearer and no agent, the task header changes
    nothing either. The task header twice is no task, so the run reads
    nothing."""
    w = armed.w
    wide = w.all - {w.h}
    no_agent = {**_member_headers(), RUN_TASK_HEADER: w.x}
    assert _reads(armed, no_agent, w.all) == wide

    twice = [(k, v) for k, v in _run(w.x).items()] + [(RUN_TASK_HEADER, w.x)]
    assert _reads(armed, twice, w.all) == set()

    monkeypatch.setenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", "1")
    wrong = {**_run(w.x), "Authorization": "Bearer not-the-token"}
    assert _reads(armed, wrong, w.all) == wide
    assert _listed(armed, wrong) == wide


# ── Fix round 1: the reads outside the seam ─────────────────────────────────
#
# Each route below reads pm_tasks or pm_projects without `Visibility`. Each
# test is red when the route does not AND the run's reach (R7).


def test_assigned_to_me_of_a_run_holds_only_its_reach(armed, app_engine) -> None:  # noqa: F811
    """``GET /projects/assigned-to-me``: the assigner gets each task assigned
    to them. The run gets only those in its reach."""
    w = armed.w

    def ids(headers: Any) -> set[str]:
        r = _get(armed, "/projects/assigned-to-me", headers, {"page_size": 100})
        assert r.status_code == 200, r.text
        return {str(row["id"]) for row in r.json()["rows"]} & w.all

    assert ids(_member_headers()) == {w.x, w.y, w.v, w.w}
    assert ids(_run(w.x)) == {w.x, w.y}
    assert ids(_run(None)) == set()


def test_my_led_of_a_run_holds_only_its_reach(armed, app_engine) -> None:  # noqa: F811
    """``GET /projects/my/led``: the assigner leads P1 and R2. The run sees
    P1 only, with its own tasks there."""
    w = armed.w

    def led(headers: Any) -> dict[str, set[str]]:
        r = _get(armed, "/projects/my/led", headers)
        assert r.status_code == 200, r.text
        return {row["id"]: {t["id"] for t in row["my_tasks"]} for row in r.json()["rows"]}

    assert set(led(_member_headers())) == {w.p1, w.r2}
    assert led(_run(w.x)) == {w.p1: {w.x, w.y}}
    assert led(_run(None)) == {}


def test_my_contexts_of_a_run_count_only_its_reach(armed, app_engine) -> None:  # noqa: F811
    """``GET /projects/my/contexts``: the context of W is out of the reach of
    a run of X."""

    def contexts(headers: Any) -> set[str]:
        r = _get(armed, "/projects/my/contexts", headers)
        assert r.status_code == 200, r.text
        return {row["context"] for row in r.json()["rows"]}

    assert {"@in-reach", "@other-tree"} <= contexts(_member_headers())
    assert contexts(_run(armed.w.x)) == {"@in-reach"}


def test_the_calendar_of_a_run_holds_no_entries(armed, monkeypatch, app_engine) -> None:  # noqa: F811
    """``GET /projects/my/calendar``: with ``CALENDAR_EVENTS`` on, the
    assigner gets the ``entries`` key. A run reads no calendar entry."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "calendar_events", True)
    window = {"start": "2030-01-06T00:00:00+00:00", "end": "2030-01-13T00:00:00+00:00"}
    member = _get(armed, "/projects/my/calendar", _member_headers(), window)
    assert member.status_code == 200 and "entries" in member.json(), member.text
    run = _get(armed, "/projects/my/calendar", _run(armed.w.x), window)
    assert run.status_code == 200 and "entries" not in run.json(), run.text


def test_the_planner_of_a_run_reads_only_its_reach(armed, app_engine) -> None:  # noqa: F811
    """``GET /projects/my/calendar/estimate-stats`` (the planner's lens
    source): the assigner has a timed block on X and on W. The run counts
    the one on X."""

    def samples(headers: Any) -> int:
        r = _get(armed, "/projects/my/calendar/estimate-stats", headers)
        assert r.status_code == 200, r.text
        return int(r.json()["samples"])

    assert samples(_member_headers()) == 2
    assert samples(_run(armed.w.x)) == 1
    assert samples(_run(None)) == 0


# ── Fix round 2: the allowlist of the run gate ──────────────────────────────
#
# `run_gate.RUN_ALLOWED_ROUTES` names a narrowing test for each route that a
# run may reach. These are the tests the earlier rounds did not hold.


def _call(armed: Any, method: str, path: str, headers: Any,
          body: Any = None) -> httpx.Response:
    """One request of the real gateway with a JSON body."""

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=armed.app), base_url=GATEWAY,
        ) as c:
            return await c.request(method, path, headers=headers, json=body)

    async def scoped() -> httpx.Response:
        async with tenant_engine_scope(armed.w.url):
            return await asyncio.create_task(go())

    return asyncio.run(scoped())


def test_the_timeline_of_a_run_holds_only_its_reach(armed, app_engine) -> None:  # noqa: F811
    """``GET /projects/tasks/{id}/timeline``: the run reads the timeline of
    its own task, and not the one of a task in another tree."""
    w = armed.w
    assert _get(armed, f"/projects/tasks/{w.w}/timeline", _member_headers()).status_code == 200
    assert _get(armed, f"/projects/tasks/{w.x}/timeline", _run(w.x)).status_code == 200
    assert _get(armed, f"/projects/tasks/{w.w}/timeline", _run(w.x)).status_code == 404


def test_the_nodes_of_a_run_hold_only_its_tree(armed, app_engine) -> None:  # noqa: F811
    """``GET /projects/nodes`` and ``GET /projects/nodes/{id}``: the run sees
    the projects of its tree that an ``org`` or ``group:`` grant shows, and no
    other project."""
    w = armed.w

    def nodes(headers: Any) -> set[str]:
        r = _get(armed, "/projects/nodes", headers)
        assert r.status_code == 200, r.text
        return {str(row["id"]) for row in r.json()["rows"]}

    assert {w.p1, w.r2} <= nodes(_member_headers())
    seen = nodes(_run(w.x))
    assert w.p1 in seen and w.r2 not in seen, seen
    assert _get(armed, f"/projects/nodes/{w.r2}", _member_headers()).status_code == 200
    assert _get(armed, f"/projects/nodes/{w.r2}", _run(w.x)).status_code == 404
    assert _get(armed, f"/projects/nodes/{w.p1}", _run(w.x)).status_code == 200


def test_a_run_writes_nothing_out_of_its_reach(armed, app_engine) -> None:  # noqa: F811
    """The gap 5 writes on the allowlist: each one answers 404 for a task, or
    a comment, out of the run's reach, and writes nothing there."""
    w = armed.w
    r = _call(armed, "POST", f"/projects/tasks/{w.w}/comments", _member_headers(),
              {"body": "the assigner's words on W"})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    for method, path, body in (
        ("POST", f"/projects/tasks/{w.w}/comments", {"body": "out of reach"}),
        ("PATCH", f"/projects/tasks/{w.w}", {"description": "out of reach"}),
        ("POST", f"/projects/tasks/{w.w}/refs", {"url": "https://example.com/x"}),
        ("PATCH", f"/projects/comments/{cid}", {"body": "out of reach"}),
        ("DELETE", f"/projects/comments/{cid}", None),
    ):
        r = _call(armed, method, path, _run(w.x), body)
        assert r.status_code == 404, (method, path, r.text)
    with w.promoted.admin_engine.connect() as c:
        texts = {row.body for row in c.execute(text(
            "SELECT body FROM pm_activities WHERE task_id = CAST(:t AS uuid) "
            "AND type = 'comment'"), {"t": w.w})}
        description = c.execute(text(
            "SELECT description FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
            {"t": w.w}).scalar()
    assert texts == {"the assigner's words on W"}, texts
    assert description != "out of reach"
    # In reach, the same write lands.
    r = _call(armed, "POST", f"/projects/tasks/{w.x}/comments", _run(w.x),
              {"body": "in reach"})
    assert r.status_code == 201, r.text


def test_the_gate_answers_404_to_a_run_off_the_allowlist(armed, app_engine) -> None:  # noqa: F811
    """A route of the Projects router that is not on the allowlist answers
    404 to a run, also when the member reads it. No body names a task."""
    from fastapi.routing import iter_route_contexts

    w = armed.w
    templates = {c.path for c in iter_route_contexts(armed.app.routes)}
    for path in ("/projects/decisions", "/projects/my/reminders",
                 "/projects/my/focus-sessions", f"/projects/tasks/{w.x}/relations",
                 "/projects/search"):
        # The route exists. The member reaches the two reads of a task.
        assert path.replace(w.x, "{task_id}") in templates, path
        if path.endswith(("/relations", "/search")):
            member = _get(armed, path, _member_headers(), {"q": "Sibling"})
            assert member.status_code == 200, (path, member.text)
        r = _get(armed, path, _run(w.x), {"q": "Sibling"})
        assert r.status_code == 404, (path, r.text)
        assert r.json() == {"detail": "Not Found"}, (path, r.text)


def test_the_parent_of_a_task_in_reach_stays_hidden_out_of_reach(armed, app_engine) -> None:  # noqa: F811
    """D3. ``C`` is in the run's reach, and its parent ``V`` is not. The
    assigner's inbox names the parent. The run's inbox and single read show
    the parent as hidden, with no title."""
    w = armed.w

    def parent_in_inbox(headers: Any) -> Any:
        r = _get(armed, "/projects/my/inbox", headers,
                 {"include_deferred": "true", "page_size": 100})
        assert r.status_code == 200, r.text
        [row] = [x for x in r.json()["rows"] if str(x["id"]) == w.c]
        return row.get("parent")

    assert parent_in_inbox(_member_headers())["title"] == "Shown by an email grant"
    assert parent_in_inbox(_run(w.x)) == {"hidden": True}
    r = _get(armed, f"/projects/my/tasks/{w.c}", _run(w.x))
    assert r.status_code == 200 and r.json()["parent"] == {"hidden": True}, r.text


def test_a_child_with_a_name_outside_the_rule_does_not_start(monkeypatch) -> None:
    """P2 (a). Inside a dispatched run, a child whose name fails
    ``RUN_AGENT_PATTERN`` would bind no ``X-Run-Agent``, so its calls would
    carry the member's full reach. The three delegation tools refuse it.
    Outside a run, the name rule does not refuse anything."""
    from acb_common.settings import run_agent_scope
    from acb_skills import agent_tools
    from orchestrator import executor

    started: list[str] = []

    async def run(agent: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        started.append(agent)
        return {"answer": "done"}

    monkeypatch.setattr(executor, "run_agent", run)

    async def go() -> list[str]:
        with run_agent_scope(AGENT, str(uuid.uuid4())):
            return [
                await agent_tools.call_agent("Bad Name", "Read the other tree."),
                await agent_tools.call_agent_background("x" * 65, "Read it later."),
            ]

    said = asyncio.run(go())
    assert all("not a valid agent name" in line for line in said), said
    assert started == []
    assert agent_tools._delegation_refusal("Bad Name") is None


# ── Fix round 3: every allowed route, probed for a leak ─────────────────────
#
# Each key of `run_gate.RUN_ALLOWED_ROUTES` gets one probe: a request of the
# run of X on the REAL gateway app (`gateway.main.app`). The body of the
# answer must hold no id and no title of W (another tree), Q (personal), V
# (email grant only) or X2 (personal). A key with no probe fails, so a route
# added to the allowlist stays red until somebody probes it.

#: The ids and titles that no answer of a run of X may hold.
_OUT_OF_REACH_TITLES = ("Other tree", "Personal sibling", "Shown by an email grant",
                        "Personal run task")


def _comment_by_run(armed: Any, app: Any, body: str) -> str:
    """A comment of the run on X, and its id."""
    r = _call_app(armed, app, "POST", f"/projects/tasks/{armed.w.x}/comments",
                  _run(armed.w.x), {"body": body})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


#: ``(METHOD, template) -> probe(armed, app) -> (path, query, json body)``.
PROBES: dict[tuple[str, str], Any] = {
    ("GET", "/projects/tasks"): lambda a, app: ("/projects/tasks", {"page_size": 100}, None),
    # C is in reach, and its parent V is not: the answer must not hold V's id.
    ("GET", "/projects/tasks/{task_id}"): lambda a, app: (f"/projects/tasks/{a.w.c}", None, None),
    ("GET", "/projects/tasks/{task_id}/timeline"):
        lambda a, app: (f"/projects/tasks/{a.w.x}/timeline", None, None),
    ("GET", "/projects/nodes"): lambda a, app: ("/projects/nodes", None, None),
    ("GET", "/projects/nodes/{project_id}"): lambda a, app: (f"/projects/nodes/{a.w.p1}", None, None),
    ("GET", "/projects/my/inbox"):
        lambda a, app: ("/projects/my/inbox", {"include_deferred": "true", "page_size": 100}, None),
    ("GET", "/projects/my/tasks/{task_id}"): lambda a, app: (f"/projects/my/tasks/{a.w.c}", None, None),
    ("GET", "/projects/my/tasks/{task_id}/lanes"):
        lambda a, app: (f"/projects/my/tasks/{a.w.x}/lanes", None, None),
    ("GET", "/projects/my/areas"): lambda a, app: ("/projects/my/areas", None, None),
    ("GET", "/projects/assigned-to-me"):
        lambda a, app: ("/projects/assigned-to-me", {"page_size": 100}, None),
    ("GET", "/projects/my/led"): lambda a, app: ("/projects/my/led", None, None),
    ("GET", "/projects/my/contexts"): lambda a, app: ("/projects/my/contexts", None, None),
    ("GET", "/projects/my/calendar"): lambda a, app: (
        "/projects/my/calendar",
        {"start": "2000-01-01T00:00:00+00:00", "end": "2100-01-01T00:00:00+00:00"}, None),
    ("GET", "/projects/my/calendar/estimate-stats"):
        lambda a, app: ("/projects/my/calendar/estimate-stats", None, None),
    ("POST", "/projects/tasks/{task_id}/comments"):
        lambda a, app: (f"/projects/tasks/{a.w.x}/comments", None, {"body": "probe"}),
    ("PATCH", "/projects/comments/{activity_id}"): lambda a, app: (
        f"/projects/comments/{_comment_by_run(a, app, 'probe to edit')}", None,
        {"body": "probe, edited"}),
    ("DELETE", "/projects/comments/{activity_id}"): lambda a, app: (
        f"/projects/comments/{_comment_by_run(a, app, 'probe to delete')}", None, None),
    ("PATCH", "/projects/tasks/{task_id}"):
        lambda a, app: (f"/projects/tasks/{a.w.c}", None, {"description": "probe"}),
    ("POST", "/projects/tasks/{task_id}/refs"):
        lambda a, app: (f"/projects/tasks/{a.w.x}/refs", None,
                        {"url": "https://github.com/acme/widgets/pull/9"}),
}


def _call_app(armed: Any, app: Any, method: str, path: str, headers: Any,
              body: Any = None, params: dict[str, Any] | None = None) -> httpx.Response:
    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=GATEWAY,
        ) as c:
            return await c.request(method, path, headers=headers, json=body, params=params)

    async def scoped() -> httpx.Response:
        async with tenant_engine_scope(armed.w.url):
            return await asyncio.create_task(go())

    return asyncio.run(scoped())


def _allowed_keys() -> list[tuple[str, str]]:
    from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES

    return sorted(RUN_ALLOWED_ROUTES)


@pytest.mark.parametrize("key", _allowed_keys(), ids=lambda k: f"{k[0]} {k[1]}")
def test_every_allowed_route_leaks_nothing_out_of_reach(
    armed, monkeypatch, app_engine, key,  # noqa: F811
) -> None:
    """The run of X calls the route through the real gateway app. No id and
    no title of W, Q, V or X2 is in the answer. A key with no probe fails."""
    from acb_common import get_settings
    from gateway.main import app

    probe = PROBES.get(key)
    if probe is None:
        pytest.fail(f"{key} is on RUN_ALLOWED_ROUTES with no probe in PROBES")
    # The dark flags a leaking route would sit behind are ON, so a route that
    # leaks when allowed shows it here (the R7 of this test).
    settings = get_settings()
    for name in ("calendar_events", "waiting_orgs", "decisions_orgs"):
        assert hasattr(settings, name), name
        monkeypatch.setattr(settings, name, True if name == "calendar_events" else "*")
    w = armed.w
    path, params, body = probe(armed, app)
    r = _call_app(armed, app, key[0], path, _run(w.x), body, params)
    # Each allowed route serves the run: 2xx, and nothing out of reach.
    assert 200 <= r.status_code < 300, (key, r.status_code, r.text)
    answer = r.text
    for secret in (w.w, w.q, w.v, w.x2, *_OUT_OF_REACH_TITLES):
        assert secret not in answer, (key, secret, answer[:400])


def test_a_run_call_with_no_member_is_refused(armed, app_engine) -> None:  # noqa: F811
    """Item 2: a call of a run that names no member (``internal_auth_headers()``
    alone) reached branch 1b as the service principal, with every grant, and
    the run gate did not see it. Now it resolves to nobody: 401."""
    w = armed.w
    for headers in (
        {"Authorization": f"Bearer {INTERNAL}", RUN_AGENT_HEADER: AGENT,
         RUN_TASK_HEADER: w.x},
        {"Authorization": f"Bearer {INTERNAL}", RUN_TASK_HEADER: w.x},
    ):
        r = _get(armed, f"/projects/tasks/{w.w}", headers)
        assert r.status_code == 401, (headers, r.text)


# ── Final round: the run check against gap 1's ledger ───────────────────────


def _ledger(w: Any, task: str) -> list[tuple[Any, Any]]:
    with w.promoted.admin_engine.connect() as c:
        return [(r.closed_at, r.close_state) for r in c.execute(text(
            "SELECT closed_at, close_state FROM pm_agent_dispatch_runs "
            "WHERE task_id = CAST(:t AS uuid)"), {"t": task})]


def test_a_second_check_that_fails_frees_the_ledger_slot(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """P2 (a). The check in ``on_event`` passes, and the second check, when
    the run starts, fails on a read error. No run starts. The started row and
    gap 1's ledger row close at once, and the row does not say that the
    member may not run the agent."""
    from gateway.routes.projects import agent_dispatch
    from orchestrator import executor

    w = armed.w
    verdicts = [agent_dispatch.RUN_CHECK_OK, agent_dispatch.RUN_CHECK_FAILED]

    async def flaky(member: str, agent: str, org: str) -> str:
        return verdicts.pop(0)

    runs: list[str] = []

    async def run(agent: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        runs.append(agent)
        return {"answer": "done"}

    monkeypatch.setattr(agent_dispatch, "run_check", flaky)
    monkeypatch.setattr(executor, "run_agent", run)
    _dispatch(armed, w.y, ASSIGNER)
    assert runs == [] and verdicts == []
    rows = [(dict(r.meta).get("state"), dict(r.meta).get("reason"), r.body)
            for r in _timeline(w, w.y)]
    assert [(s, why) for s, why, _ in rows] == [
        ("started", None), ("not_started", agent_dispatch.RUN_CHECK_FAILED)], rows
    assert "may not run" not in rows[-1][2] and "check of the permission" in rows[-1][2]
    ledger = _ledger(w, w.y)
    assert len(ledger) == 1 and ledger[0][0] is not None and ledger[0][1] == "failed", ledger


def test_a_skipped_event_writes_no_refused_row(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """P2 (b). A member denied the agent assigns a task in a paused project,
    and a task whose run of the agent is live. ``on_event`` skips both, so
    neither event writes a row: the run check comes after the skips."""
    from gateway.routes.projects import agent_dispatch

    w = armed.w
    p, org = w.promoted, w.org
    paused = _project(p, org, "Paused tree")
    status = _status(p, org, paused)
    _one(p, org, "UPDATE pm_projects SET status = 'on_hold' WHERE id = CAST(:p AS uuid) "
         "RETURNING id", p=paused)
    task = _task(p, org, paused, paused, status, "Paused work")
    _dispatch(armed, task, DENIED)
    assert _timeline(w, task) == []

    monkeypatch.setattr(agent_dispatch, "_LIVE", {(w.v, AGENT)})
    _dispatch(armed, w.v, DENIED)
    assert _timeline(w, w.v) == []


def test_a_cancel_during_the_second_check_closes_the_rows(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """Reviewer P2. A restart cancels the run (``stop_runs``) while the
    second check waits on its read. The cancel closes the started row and
    gap 1's ledger row, as any other cancel does, and no run starts."""
    from gateway.routes.projects import agent_dispatch
    from orchestrator import executor

    w = armed.w
    calls: list[str] = []
    waiting = asyncio.Event()

    async def check(member: str, agent: str, org: str) -> str:
        calls.append(agent)
        if len(calls) == 1:
            return agent_dispatch.RUN_CHECK_OK  # the check of `on_event`
        waiting.set()
        await asyncio.Event().wait()  # the second check never answers
        return agent_dispatch.RUN_CHECK_OK

    runs: list[str] = []

    async def run(agent: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        runs.append(agent)
        return {"answer": "done"}

    monkeypatch.setattr(agent_dispatch, "run_check", check)
    monkeypatch.setattr(executor, "run_agent", run)
    event = {
        "task_id": w.v, "assignees": [f"agent:{AGENT}"],
        "organization_id": w.org, agent_dispatch.MEMBER_KEY: ASSIGNER,
    }

    async def go() -> None:
        async with tenant_engine_scope(w.url):
            await agent_dispatch.on_event("projects", "pm.task.assigned", event)
            await asyncio.wait_for(waiting.wait(), timeout=30)
            await agent_dispatch.stop_runs()
            await _settle()

    asyncio.run(go())
    assert runs == []
    states = [dict(r.meta).get("state") for r in _timeline(w, w.v)]
    assert states == ["started", "failed"], states
    ledger = _ledger(w, w.v)
    assert len(ledger) == 1 and ledger[0][0] is not None, ledger

