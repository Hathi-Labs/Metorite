"""H-444 gap 5 (D-PM-9): a write of a dispatched run names the agent.

Spec: ``project-docs/specs/project_management_app.md`` §6.4, gap 5.

A member assigns a task to ``agent:<name>``. The sink
``agent_dispatch._run_and_record`` binds ``acb_common.settings.RUN_AGENT``
around the run, so each internal call of the run sends ``X-Run-Agent``.
Branch 1a of the REAL ``acb_auth.deps.get_current_user`` copies a valid name
into ``UserContext.run_agent``, and only when the internal bearer checks.
``core.capture_actor_via`` then binds ``dispatch:<name>``, and
``core.record_activity`` writes ``created_by = agent:<name>`` with the member
in ``meta.on_behalf_of``.

No stand-in replaces the auth dependency here. The internal token is set,
and each member is a real member of the organization, with a role, a
membership and a grant on the task's project. The rows are real rows on the
H3 rehearsal's phase-4 catalog, read and written as its NOSUPERUSER
NOBYPASSRLS role (R8).

Mutations this suite catches (R7):

* the sink binds no ``run_agent_scope``: tests 1 and 2 see the member;
* ``internal_auth_headers`` sends no ``X-Run-Agent``: tests 1 and 2;
* branch 1a reads no header: tests 1, 2 and the first half of test 4;
* ``capture_actor_via`` binds no dispatch via: tests 1, 2 and 4;
* ``record_activity`` does not move ``created_by``: tests 1, 2 and 4;
* the signal is bound for every run, not only by the sink: test 3;
* a branch other than 1a reads the header: the second half of test 4, test 5;
* the name rule accepts any value: the third half of test 4;
* a forged ``X-Actor-Via: dispatch:<name>`` header is trusted: test 5.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_projects_agent_dispatch_actor_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import types
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("skill_projects", reason="skill-projects not installed")
pytest.importorskip("skill_my_tasks", reason="skill-my-tasks not installed")

import httpx
from sqlalchemy import text

from tests.unit._sandbox_tools_fakes import short_tmp  # noqa: F401 — a fixture
from tests.unit._tenant_ladder import tenant_engine_scope

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_projects_agent_dispatch_run import (  # noqa: F401
    AGENT,
    COMMENT,
    _comment_step,
    _settle,
    _timeline,
    board,
    model,
)

pytestmark = _DB_GATE

INTERNAL = "h444-gap5-internal-token"
DOMAIN = "dispatch.test"
EDITOR = f"gap5-editor@{DOMAIN}"
MY_TASKS_AGENT = "my-tasks-assistant"
NEW_TITLE = "Write the launch notes, second draft"
GATEWAY = "http://gateway.test"


# ── Real members of org B ───────────────────────────────────────────────────


def _one(cat: Any, org: str, sql: str, **params: Any) -> Any:
    """One admin write with the tenant GUC set. Returns the first column."""
    with cat.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": org})
        row = c.execute(text(sql), params).first()
    return row[0] if row is not None else None


@pytest.fixture(scope="module")
def staff(promoted):  # noqa: F811
    """The editor: an identity, an active membership, an app user and a role
    that holds ``feature:projects`` in org B. The real resolver reads each."""
    p, org = promoted, promoted.org_b
    identity = _one(p, org, "INSERT INTO user_identity (email, display_name) "
                    "VALUES (:e, :e) ON CONFLICT DO NOTHING RETURNING id", e=EDITOR)
    if identity is None:
        identity = _one(p, org, "SELECT id FROM user_identity WHERE email = :e", e=EDITOR)
    _one(p, org, "INSERT INTO org_membership (organization_id, user_id, status) "
         "VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active') RETURNING user_id",
         o=org, u=str(identity))
    app_user = _one(p, org, "INSERT INTO app_user (email, display_name, "
                    "organization_id, status) VALUES (:e, :e, CAST(:o AS uuid), "
                    "'active') RETURNING id", e=EDITOR, o=org)
    role = _one(p, org, "INSERT INTO org_role (organization_id, slug, display_name) "
                "VALUES (CAST(:o AS uuid), 'gap5-editor', 'gap5-editor') RETURNING id",
                o=org)
    _one(p, org, "INSERT INTO org_role_permission (role_id, permission) VALUES "
         "(CAST(:r AS uuid), 'feature:projects') RETURNING role_id", r=str(role))
    _one(p, org, "INSERT INTO user_role (user_id, role_id) VALUES (CAST(:u AS uuid), "
         "CAST(:r AS uuid)) RETURNING user_id", u=str(app_user), r=str(role))
    return promoted


@pytest.fixture
def work(board, staff):  # noqa: F811
    """The board's task, with a grant on its project for the editor, and the
    editor among its assignees."""
    wb = board
    org = wb.org
    _one(wb.promoted, org, "INSERT INTO pm_project_grants (id, project_id, "
         "organization_id, subject, created_by) VALUES (CAST(:g AS uuid), "
         "CAST(:pr AS uuid), CAST(:o AS uuid), :e, :e) RETURNING id",
         g=str(uuid.uuid4()), pr=wb.project, o=org, e=EDITOR)
    _one(wb.promoted, org, "INSERT INTO pm_task_assignees (organization_id, "
         "task_id, assignee, assigned_by) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), "
         ":e, :e) RETURNING task_id", o=org, t=wb.task, e=EDITOR)
    return wb


# ── The real gateway: the Projects router behind the real auth ──────────────


def _gateway_app() -> Any:
    from acb_auth import require_authenticated
    from fastapi import FastAPI
    from gateway.routes.projects import router

    app = FastAPI(dependencies=[require_authenticated(public=frozenset())])
    app.include_router(router)
    return app


def _client_module(real: Any, app: Any) -> Any:
    """A stand-in for a client module's ``httpx``: each ``AsyncClient`` it
    opens reaches *app* in-process. Every other name is the real one."""
    names = {k: getattr(httpx, k) for k in dir(httpx) if not k.startswith("_")}
    names["AsyncClient"] = lambda **kw: real(
        transport=httpx.ASGITransport(app=app), **kw)
    return types.SimpleNamespace(**names)


@pytest.fixture
def armed(monkeypatch, work):
    """The real auth seam, armed. The two skill clients reach the gateway
    in-process. The editor approves each card."""
    import skill_my_tasks.core as my_tasks
    import skill_projects.client as client
    from acb_auth import access as access_module
    from acb_auth.access import invalidate as invalidate_access

    from tests.unit._projects_agent_fakes import approve

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.setenv("PROJECTS_AGENT_DISPATCH", "1")
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    app = _gateway_app()
    real = httpx.AsyncClient
    monkeypatch.setattr(client, "httpx", _client_module(real, app))
    monkeypatch.setattr(client, "gateway_url", lambda: GATEWAY)
    monkeypatch.setattr(my_tasks, "httpx", _client_module(real, app))
    monkeypatch.setattr(my_tasks, "_gateway_url", lambda: GATEWAY)
    approve(monkeypatch)
    try:
        yield SimpleNamespace(wb=work, app=app)
    finally:
        invalidate_access()


def _rows(wb: Any, kind: str) -> list[tuple[str, dict[str, Any]]]:
    """``(created_by, meta)`` of the task's rows of *kind*, oldest first."""
    with wb.promoted.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT created_by, meta FROM pm_activities WHERE task_id = "
            "CAST(:t AS uuid) AND type = :k ORDER BY created_at, seq"),
            {"t": wb.task, "k": kind})
        return [(r.created_by, dict(r.meta or {})) for r in rows]


def _dispatch(wb: Any, agent: str) -> None:
    """``pm.task.assigned`` from the editor, through the real sink."""
    from gateway.routes.projects import agent_dispatch

    event = {
        "task_id": wb.task, "assignees": [f"agent:{agent}"],
        "organization_id": wb.org, agent_dispatch.MEMBER_KEY: EDITOR,
    }

    async def go() -> None:
        async with tenant_engine_scope(wb.url):
            await agent_dispatch.on_event("projects", "pm.task.assigned", event)
            await _settle()

    asyncio.run(go())


def _post(wb: Any, app: Any, headers: dict[str, str], body: str) -> httpx.Response:
    """One comment request of the real gateway, with *headers* only."""

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=GATEWAY,
        ) as c:
            return await c.post(f"/projects/tasks/{wb.task}/comments",
                                json={"body": body}, headers=headers)

    async def scoped() -> httpx.Response:
        async with tenant_engine_scope(wb.url):
            return await asyncio.create_task(go())

    return asyncio.run(scoped())


def _comment_of(wb: Any, body: str) -> tuple[str, dict[str, Any]]:
    """``(created_by, meta)`` of the one comment with *body*."""
    with wb.promoted.admin_engine.connect() as c:
        rows = list(c.execute(text(
            "SELECT created_by, meta FROM pm_activities WHERE task_id = "
            "CAST(:t AS uuid) AND type = 'comment' AND body = :b"),
            {"t": wb.task, "b": body}))
    assert len(rows) == 1, rows
    return rows[0].created_by, dict(rows[0].meta or {})


def _as_agent(agent: str) -> tuple[str, dict[str, Any]]:
    return f"agent:{agent}", {"via": f"dispatch:{agent}", "on_behalf_of": EDITOR}


# ── 1. A dispatched skill-projects write ───────────────────────────────────


def test_a_dispatched_comment_is_the_agents_for_the_editor(
    armed, model, app_engine,  # noqa: F811
) -> None:
    """The editor assigns the task to the agent. The agent's comment reaches
    the real route through the real branch 1a. The row names the agent, the
    via names the dispatch, and the editor is the member it acted for."""
    wb = armed.wb
    model.steps.append(_comment_step(wb))
    _dispatch(wb, AGENT)
    assert [r.meta.get("state") for r in _timeline(wb)] == ["started", "finished"]
    assert _comment_of(wb, COMMENT) == _as_agent(AGENT)


# ── 2. A dispatched skill-my-tasks write ───────────────────────────────────


def test_a_dispatched_my_tasks_update_is_the_agents_for_the_editor(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """The same rule for a ``skill-my-tasks`` write, which shows no card and
    sends no ``X-Actor-Via``. The sink is real. Only the run is a stand-in: it
    binds the member as the executor does, and calls the real tool."""
    from acb_skills.memory_tools import _set_memory_user_id
    from orchestrator import executor
    from skill_my_tasks.core import my_tasks_update

    wb = armed.wb
    said: list[str] = []

    async def run(agent: str, payload: dict[str, Any], **kw: Any) -> dict[str, Any]:
        _set_memory_user_id(kw["session_user"])
        said.append(await my_tasks_update(wb.task, title=NEW_TITLE))
        return {"answer": said[-1]}

    monkeypatch.setattr(executor, "run_agent", run)
    _dispatch(wb, MY_TASKS_AGENT)
    assert said and said[0].startswith("Updated"), said
    changes = _rows(wb, "field_change")
    assert len(changes) == 1, changes
    created_by, meta = changes[0]
    assert meta.pop("changes")[0]["new"] == NEW_TITLE
    assert (created_by, meta) == _as_agent(MY_TASKS_AGENT)


# ── 3. A run that is not a dispatch ────────────────────────────────────────


def test_a_run_that_is_not_a_dispatch_keeps_the_member_and_the_chat_via(
    armed, model, app_engine,  # noqa: F811
) -> None:
    """The same agent and the same tool, run as a chat run is: the real
    executor, with the editor as the verified member, and no sink. The row
    keeps the editor and ``chat:projects-assistant``."""
    from gateway.routes.projects.agent_dispatch import run_payload
    from orchestrator.executor import run_agent

    wb = armed.wb
    model.steps.append(_comment_step(wb))

    async def go() -> None:
        async with tenant_engine_scope(wb.url):
            await run_agent(AGENT, run_payload("Comment on the task.", EDITOR),
                            organization_id=wb.org, session_user=EDITOR,
                            solo_room=False)
            await _settle()

    asyncio.run(go())
    assert _comment_of(wb, COMMENT) == (EDITOR, {"via": "chat:projects-assistant"})


# ── 4. The header counts only with the bearer, and only with a valid name ──


def test_the_run_header_counts_only_with_the_bearer_and_a_valid_name(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """With the internal bearer, ``X-Run-Agent`` names the agent, and the
    raw ``X-Actor-Via`` moves nothing. With a wrong bearer the request
    resolves the editor through branch 2 (the escape hatch is on, so the
    write lands), and the header is ignored. A name outside the rule is
    ignored too."""
    wb, app = armed.wb, armed.app
    good = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": EDITOR}
    r = _post(wb, app, {**good, "X-Run-Agent": AGENT,
                           "X-Actor-Via": "chat:projects-assistant"}, "with the bearer")
    assert r.status_code == 201, r.text
    assert _comment_of(wb, "with the bearer") == _as_agent(AGENT)

    monkeypatch.setenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", "1")
    wrong = {"Authorization": "Bearer not-the-token", "X-User-Email": EDITOR,
             "X-Run-Agent": AGENT}
    r = _post(wb, app, wrong, "with a wrong bearer")
    assert r.status_code == 201, r.text
    assert _comment_of(wb, "with a wrong bearer") == (EDITOR, {})

    for n, name in enumerate(("Projects-Assistant", "agent:x", "a b", "x" * 56)):
        body = f"with a bad name {n}"
        r = _post(wb, app, {**good, "X-Run-Agent": name}, body)
        assert r.status_code == 201, (name, r.text)
        assert _comment_of(wb, body) == (EDITOR, {}), name


# ── 5. A forged signal on a member request ─────────────────────────────────


def test_a_forged_signal_on_a_member_request_is_ignored(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """A member's own request reaches the gateway through the BFF (branch 1a,
    the bearer and the member's address), and the BFF sends no
    ``X-Run-Agent``. A header that says ``dispatch:<name>`` is forged, so it
    stamps nothing. A member request with no bearer (branch 2, the escape
    hatch) ignores ``X-Run-Agent`` and the forged header both."""
    wb, app = armed.wb, armed.app
    forged = {"X-Actor-Via": f"dispatch:{AGENT}"}
    member = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": EDITOR}
    r = _post(wb, app, {**member, **forged}, "from the browser")
    assert r.status_code == 201, r.text
    assert _comment_of(wb, "from the browser") == (EDITOR, {})

    monkeypatch.setenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", "1")
    bare = {"X-User-Email": EDITOR, "X-Run-Agent": AGENT, **forged}
    r = _post(wb, app, bare, "with no bearer")
    assert r.status_code == 201, r.text
    assert _comment_of(wb, "with no bearer") == (EDITOR, {})
    # Nothing in this test wrote as the agent.
    assert all(who == EDITOR for who, _ in _rows(wb, "comment")), _rows(wb, "comment")
