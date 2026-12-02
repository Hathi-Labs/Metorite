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
OTHER = f"gap5-other@{DOMAIN}"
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


def _member(p: Any, org: str, email: str, slug: str) -> None:
    """An identity, an active membership, an app user and a role that holds
    ``feature:projects`` in *org*. The real resolver reads each."""
    identity = _one(p, org, "INSERT INTO user_identity (email, display_name) "
                    "VALUES (:e, :e) ON CONFLICT DO NOTHING RETURNING id", e=email)
    if identity is None:
        identity = _one(p, org, "SELECT id FROM user_identity WHERE email = :e", e=email)
    _one(p, org, "INSERT INTO org_membership (organization_id, user_id, status) "
         "VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active') RETURNING user_id",
         o=org, u=str(identity))
    app_user = _one(p, org, "INSERT INTO app_user (email, display_name, "
                    "organization_id, status) VALUES (:e, :e, CAST(:o AS uuid), "
                    "'active') RETURNING id", e=email, o=org)
    role = _one(p, org, "INSERT INTO org_role (organization_id, slug, display_name) "
                "VALUES (CAST(:o AS uuid), :s, :s) RETURNING id", o=org, s=slug)
    _one(p, org, "INSERT INTO org_role_permission (role_id, permission) VALUES "
         "(CAST(:r AS uuid), 'feature:projects') RETURNING role_id", r=str(role))
    # H-444 gap 4: the sink checks `agents:run:<name>` before a run starts.
    _one(p, org, "INSERT INTO org_role_permission (role_id, permission) VALUES "
         "(CAST(:r AS uuid), 'agents:run:*') RETURNING role_id", r=str(role))
    _one(p, org, "INSERT INTO user_role (user_id, role_id) VALUES (CAST(:u AS uuid), "
         "CAST(:r AS uuid)) RETURNING user_id", u=str(app_user), r=str(role))


@pytest.fixture(scope="module")
def staff(promoted):  # noqa: F811
    """Two real members of org B: the editor, who assigns, and a colleague."""
    _member(promoted, promoted.org_b, EDITOR, "gap5-editor")
    _member(promoted, promoted.org_b, OTHER, "gap5-other")
    return promoted


@pytest.fixture
def work(board, staff):  # noqa: F811
    """The board's task, with a grant on its project for both members, and
    the editor among its assignees."""
    wb = board
    org = wb.org
    for email in (EDITOR, OTHER):
        _one(wb.promoted, org, "INSERT INTO pm_project_grants (id, project_id, "
             "organization_id, subject, created_by) VALUES (CAST(:g AS uuid), "
             "CAST(:pr AS uuid), CAST(:o AS uuid), :e, :e) RETURNING id",
             g=str(uuid.uuid4()), pr=wb.project, o=org, e=email)
    _one(wb.promoted, org, "INSERT INTO pm_task_assignees (organization_id, "
         "task_id, assignee, assigned_by) VALUES (CAST(:o AS uuid), CAST(:t AS uuid), "
         ":e, :e) RETURNING task_id", o=org, t=wb.task, e=EDITOR)
    return wb


# ── The real gateway: the Projects router behind the real auth ──────────────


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


def _call(wb: Any, app: Any, method: str, path: str, headers: Any,
          body: Any = None) -> httpx.Response:
    """One request of the real gateway, with *headers* only. *headers* may be
    a list of pairs, to send one header twice.

    H-444 gap 4: a run sends its task beside its agent. A dict with
    ``X-Run-Agent`` and no ``X-Run-Task`` gets the board's task, as the sink
    binds it. A list of pairs is sent as it is."""
    if isinstance(headers, dict) and "X-Run-Agent" in headers:
        headers = {"X-Run-Task": wb.task, **headers}

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=GATEWAY,
        ) as c:
            return await c.request(method, path, json=body, headers=headers)

    async def scoped() -> httpx.Response:
        async with tenant_engine_scope(wb.url):
            return await asyncio.create_task(go())

    return asyncio.run(scoped())


def _post(wb: Any, app: Any, headers: Any, body: str) -> httpx.Response:
    """One comment request of the real gateway, with *headers* only."""
    return _call(wb, app, "POST", f"/projects/tasks/{wb.task}/comments",
                 headers, {"body": body})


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

    for n, name in enumerate(("Projects-Assistant", "agent:x", "a b", "x" * 65)):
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


# ── Fix round 1 (the verifier and the diff review) ─────────────────────────


def _as(email: str, agent: str | None = None) -> dict[str, str]:
    """The headers of the BFF (the bearer and the member), and of a
    dispatched run when *agent* is given."""
    out = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": email}
    if agent is not None:
        out["X-Run-Agent"] = agent
    return out


def _comment_id(wb: Any, body: str) -> str:
    with wb.promoted.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT id FROM pm_activities WHERE task_id = CAST(:t AS uuid) "
            "AND type = 'comment' AND body = :b"), {"t": wb.task, "b": body}).scalar_one())


def _comment_row(wb: Any, cid: str) -> Any:
    with wb.promoted.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT created_by, body, meta, deleted_at FROM pm_activities "
            "WHERE id = CAST(:i AS uuid)"), {"i": cid}).one()


def test_a_dispatched_run_changes_only_its_own_comments(
    armed, app_engine,  # noqa: F811
) -> None:
    """1a. A run edits its own comment, and the words stay the agent's (no
    person mark). It can neither edit nor delete the assigner's comment."""
    wb, app = armed.wb, armed.app
    assert _post(wb, app, _as(EDITOR), "the editor's words").status_code == 201
    assert _post(wb, app, _as(EDITOR, AGENT), "the agent's words").status_code == 201
    mine, theirs = _comment_id(wb, "the agent's words"), _comment_id(wb, "the editor's words")

    r = _call(wb, app, "PATCH", f"/projects/comments/{mine}", _as(EDITOR, AGENT),
              {"body": "the agent's words, again"})
    assert r.status_code == 200, r.text
    row = _comment_row(wb, mine)
    assert (row.created_by, row.body) == (f"agent:{AGENT}", "the agent's words, again")
    assert "person_edited" not in dict(row.meta or {}), row.meta

    for method, body in (("PATCH", {"body": "rewritten by the agent"}), ("DELETE", None)):
        r = _call(wb, app, method, f"/projects/comments/{theirs}", _as(EDITOR, AGENT), body)
        assert r.status_code == 404, (method, r.text)
    row = _comment_row(wb, theirs)
    assert (row.created_by, row.body, row.deleted_at) == (EDITOR, "the editor's words", None)


def test_the_assigner_owns_the_agent_comment_written_for_them(
    armed, app_engine,  # noqa: F811
) -> None:
    """1b. The assigner edits and deletes the agent's comment written on their
    behalf. A colleague can do neither."""
    wb, app = armed.wb, armed.app
    assert _post(wb, app, _as(EDITOR, AGENT), "for the editor").status_code == 201
    cid = _comment_id(wb, "for the editor")

    for method, body in (("PATCH", {"body": "by the colleague"}), ("DELETE", None)):
        r = _call(wb, app, method, f"/projects/comments/{cid}", _as(OTHER), body)
        assert r.status_code == 404, (method, r.text)

    r = _call(wb, app, "PATCH", f"/projects/comments/{cid}", _as(EDITOR),
              {"body": "fixed by the editor"})
    assert r.status_code == 200, r.text
    assert _comment_row(wb, cid).body == "fixed by the editor"
    r = _call(wb, app, "DELETE", f"/projects/comments/{cid}", _as(EDITOR))
    assert r.status_code == 200, r.text
    assert _comment_row(wb, cid).deleted_at is not None


def test_a_dispatched_mention_names_the_agent_in_the_bell(
    armed, app_engine,  # noqa: F811
) -> None:
    """2. The colleague's notification of a dispatched mention names the
    agent, not the assigner."""
    wb, app = armed.wb, armed.app
    r = _post(wb, app, _as(EDITOR, AGENT), f"@{OTHER} please review")
    assert r.status_code == 201, r.text
    with wb.promoted.admin_engine.connect() as c:
        rows = list(c.execute(text(
            "SELECT kind, actor FROM pm_notifications WHERE task_id = CAST(:t AS uuid) "
            "AND recipient = :r"), {"t": wb.task, "r": OTHER}))
    assert [(x.kind, x.actor) for x in rows] == [("mention", f"agent:{AGENT}")]


def test_a_registry_name_of_64_characters_is_attributed(
    armed, app_engine,  # noqa: F811
) -> None:
    """3. A name of 64 characters, the registry's longest, is attributed. A
    longer one sends no header, and it logs a WARNING."""
    from acb_common.settings import internal_auth_headers, run_agent_scope
    from structlog.testing import capture_logs

    wb, app = armed.wb, armed.app
    longest = "a" * 63 + "z"
    r = _post(wb, app, _as(EDITOR, longest), "a long name")
    assert r.status_code == 201, r.text
    assert _comment_of(wb, "a long name") == _as_agent(longest)

    with capture_logs() as logs, run_agent_scope(longest + "z"):
        assert "X-Run-Agent" not in internal_auth_headers()
    assert [e["event"] for e in logs] == ["run_agent.name_refused"], logs
    assert logs[0]["log_level"] == "warning"
    with run_agent_scope(longest):
        assert internal_auth_headers()["X-Run-Agent"] == longest


def test_a_dispatched_link_and_reminder_keep_the_chat_source(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """4. A link of a dispatched run says ``chat``, as it did before the
    dispatch via, and not ``ui`` or ``app``. H-444 gap 4: the run gate
    refuses the reminder route to a run, so no reminder is written."""
    from acb_common import get_settings

    wb, app = armed.wb, armed.app
    r = _call(wb, app, "POST", f"/projects/tasks/{wb.task}/refs", _as(EDITOR, AGENT),
              {"url": "https://github.com/acme/widgets/pull/7"})
    assert r.status_code in (200, 201), r.text
    with wb.promoted.admin_engine.connect() as c:
        vias = [x.via for x in c.execute(text(
            "SELECT via FROM pm_task_refs WHERE task_id = CAST(:t AS uuid)"),
            {"t": wb.task})]
    assert vias == ["chat"], vias

    monkeypatch.setattr(get_settings(), "calendar_reminders", True)
    title = f"Call the supplier {uuid.uuid4()}"
    # H-444 gap 4: a reminder is not on the run gate's allowlist
    # (`run_gate.RUN_ALLOWED_ROUTES`), so a run gets 404 and writes nothing.
    r = _call(wb, app, "POST", "/projects/my/reminders", _as(EDITOR, AGENT),
              {"title": title, "fire_at": "2031-01-06T09:00:00+00:00"})
    assert r.status_code == 404, r.text
    with wb.promoted.admin_engine.connect() as c:
        sources = [x.source for x in c.execute(text(
            "SELECT source FROM reminders WHERE title = :t"), {"t": title})]
    assert sources == [], sources


def test_a_dispatched_field_change_never_folds_into_the_editors_row(
    armed, app_engine,  # noqa: F811
) -> None:
    """5a. The editor changes the description, then the run changes it at
    once. Two rows, and the second is the agent's: the fold of
    ``record_field_change`` would put the agent's edit under the editor."""
    wb, app = armed.wb, armed.app
    path = f"/projects/tasks/{wb.task}"
    for headers, words in ((_as(EDITOR), "first words"), (_as(EDITOR, AGENT), "agent words")):
        r = _call(wb, app, "PATCH", path, headers, {"description": words})
        assert r.status_code == 200, r.text
    rows = _rows(wb, "field_change")
    assert [who for who, _ in rows] == [EDITOR, f"agent:{AGENT}"], rows
    assert rows[1][1]["on_behalf_of"] == EDITOR


def test_a_run_header_sent_twice_is_ignored(
    armed, app_engine,  # noqa: F811
) -> None:
    """5b. ``X-Run-Agent`` twice, with the valid bearer: no agent."""
    wb, app = armed.wb, armed.app
    twice = [("Authorization", f"Bearer {INTERNAL}"), ("X-User-Email", EDITOR),
             ("X-Run-Agent", AGENT), ("X-Run-Agent", AGENT)]
    r = _post(wb, app, twice, "a header twice")
    assert r.status_code == 201, r.text
    assert _comment_of(wb, "a header twice") == (EDITOR, {})


def test_a_child_of_a_dispatched_run_writes_as_the_child(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """6. The dispatched run calls ``call_agent`` and ``call_agent_background``.
    Each child writes as itself, for the same assigner, and not as the
    parent. The sink and the two tools are real. The runs are stand-ins
    that call the real ``my_tasks_update``."""
    from acb_skills.agent_tools import call_agent, call_agent_background
    from acb_skills.memory_tools import _set_memory_user_id
    from orchestrator import executor
    from skill_my_tasks.core import my_tasks_update

    wb = armed.wb
    said: list[str] = []

    async def run(agent: str, payload: dict[str, Any], **kw: Any) -> dict[str, Any]:
        if payload.get("source") != "projects.agent_dispatch":  # a child
            said.append(await my_tasks_update(wb.task, title=f"Title by {agent}"))
            return {"answer": said[-1]}
        _set_memory_user_id(kw["session_user"])
        said.append(await call_agent("child-now", "Rename the task."))
        said.append(await call_agent_background("child-later", "Rename it again."))
        return {"answer": "done"}

    monkeypatch.setattr(executor, "run_agent", run)
    _dispatch(wb, MY_TASKS_AGENT)
    assert not [s for s in said if "failed" in s or "refused" in s], said
    rows = {meta["changes"][0]["new"]: (who, meta.get("via"), meta.get("on_behalf_of"))
            for who, meta in _rows(wb, "field_change")}
    assert rows == {
        f"Title by {child}": (f"agent:{child}", f"dispatch:{child}", EDITOR)
        for child in ("child-now", "child-later")
    }, rows


# ── Fix round 2 ─────────────────────────────────────────────────────────────


def test_a_run_for_another_member_cannot_reach_the_editors_agent_comment(
    armed, app_engine,  # noqa: F811
) -> None:
    """P1. The same agent, dispatched by the colleague, cannot edit or delete
    the agent's comment written for the editor. Both answer 404, and the row
    does not change."""
    wb, app = armed.wb, armed.app
    assert _post(wb, app, _as(EDITOR, AGENT), "for the editor only").status_code == 201
    cid = _comment_id(wb, "for the editor only")
    for method, body in (("PATCH", {"body": "by the colleague's run"}), ("DELETE", None)):
        r = _call(wb, app, method, f"/projects/comments/{cid}", _as(OTHER, AGENT), body)
        assert r.status_code == 404, (method, r.text)
    row = _comment_row(wb, cid)
    assert (row.created_by, row.body, row.deleted_at) == (
        f"agent:{AGENT}", "for the editor only", None)
    assert dict(row.meta or {})["on_behalf_of"] == EDITOR


def test_a_run_never_overwrites_the_assigners_correction(
    armed, app_engine,  # noqa: F811
) -> None:
    """P2. The editor corrects the agent's comment. A later run of the agent
    for the editor may neither edit nor delete it: the 403 of MCP-G9 rule 1,
    and the words stay the editor's."""
    from gateway.routes.projects.activities import AGENT_COMMENT_NOT_OWN

    wb, app = armed.wb, armed.app
    assert _post(wb, app, _as(EDITOR, AGENT), "draft by the agent").status_code == 201
    cid = _comment_id(wb, "draft by the agent")
    r = _call(wb, app, "PATCH", f"/projects/comments/{cid}", _as(EDITOR),
              {"body": "corrected by the editor"})
    assert r.status_code == 200, r.text
    for method, body in (("PATCH", {"body": "the agent again"}), ("DELETE", None)):
        r = _call(wb, app, method, f"/projects/comments/{cid}", _as(EDITOR, AGENT), body)
        assert (r.status_code, r.json().get("detail")) == (403, AGENT_COMMENT_NOT_OWN), (
            method, r.text)
    row = _comment_row(wb, cid)
    assert (row.body, row.deleted_at) == ("corrected by the editor", None)


# ── Fix round 3 ─────────────────────────────────────────────────────────────


def _correct(wb: Any, app: Any, body: str) -> str:
    """The run writes *body* for the editor, and the editor corrects it."""
    assert _post(wb, app, _as(EDITOR, AGENT), body).status_code == 201
    cid = _comment_id(wb, body)
    r = _call(wb, app, "PATCH", f"/projects/comments/{cid}", _as(EDITOR),
              {"body": f"{body}, corrected"})
    assert r.status_code == 200, r.text
    return cid


def test_a_run_out_of_reach_gets_404_not_the_403_of_a_correction(
    armed, app_engine,  # noqa: F811
) -> None:
    """The order of MCP-G9: only a comment on a task that the run can read
    reaches the 403. The editor corrected the agent's comment, then lost
    sight of the task. The run's edit and delete both answer 404."""
    wb, app = armed.wb, armed.app
    cid = _correct(wb, app, "before the move")
    with wb.promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_project_grants WHERE project_id = "
                       "CAST(:p AS uuid) AND subject = :e"), {"p": wb.project, "e": EDITOR})
        c.execute(text("DELETE FROM pm_task_assignees WHERE task_id = "
                       "CAST(:t AS uuid) AND assignee = :e"), {"t": wb.task, "e": EDITOR})
    for method, body in (("PATCH", {"body": "the agent again"}), ("DELETE", None)):
        r = _call(wb, app, method, f"/projects/comments/{cid}", _as(EDITOR, AGENT), body)
        assert r.status_code == 404, (method, r.text)
    assert _comment_row(wb, cid).body == "before the move, corrected"


def test_a_run_waits_for_a_correction_in_flight(
    armed, app_engine,  # noqa: F811
) -> None:
    """The row lock of ``_load_own_comment``. A person's correction holds the
    row, with the mark, and has not committed. The run's edit starts then.
    It waits for the commit, reads the mark, and answers 403. Without the
    lock, the run reads the old row and its UPDATE overwrites the person."""
    import threading

    from gateway.routes.projects.activities import AGENT_COMMENT_NOT_OWN

    wb, app = armed.wb, armed.app
    assert _post(wb, app, _as(EDITOR, AGENT), "in flight").status_code == 201
    cid = _comment_id(wb, "in flight")
    held, failed = threading.Event(), []

    def person() -> None:
        try:
            with wb.promoted.admin_engine.begin() as c:
                c.execute(text("SET LOCAL lock_timeout = '5s'"))
                c.execute(text(
                    "UPDATE pm_activities SET body = 'the person''s words', "
                    "meta = meta || CAST('{\"person_edited\": true}' AS jsonb) "
                    "WHERE id = CAST(:i AS uuid)"), {"i": cid})
                held.set()
                threading.Event().wait(2.0)  # the run's edit starts in this window
        except Exception as exc:  # pragma: no cover — reported below
            failed.append(exc)
            held.set()

    writer = threading.Thread(target=person, daemon=True)
    writer.start()
    assert held.wait(10)
    r = _call(wb, app, "PATCH", f"/projects/comments/{cid}", _as(EDITOR, AGENT),
              {"body": "the agent's words"})
    writer.join(15)
    assert not failed, failed
    assert (r.status_code, r.json().get("detail")) == (403, AGENT_COMMENT_NOT_OWN), r.text
    assert _comment_row(wb, cid).body == "the person's words"
