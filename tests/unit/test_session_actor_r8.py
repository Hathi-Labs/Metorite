"""LOG-2 (task 7214, WS-39): each database transaction names who acts.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.4, and the LOG-2
row of §3.8a.14. R8: a real Postgres, as the NON-privileged role, set with
``TENANT_LADDER_DATABASE_URL``. A real pool and a real trigger decide here. A
fake session would agree with each value that it gets.

**The probe.** The ``probe`` fixture puts a trigger on seven logged tables of
the scratch catalog. It keeps the four settings of the transaction, as the
trigger of LOG-3 will read them. A job whose write needs a long setup is
stubbed at its LAST step, inside the real function and the real session. The
stub reads the settings of that session (:func:`_settings`).

**The criteria**, each with the change that turns it red (R7, run 2026-12-30):

1. No leak between two users of one pooled connection. M1: ``set_config`` with
   ``false``, or a release that keeps the actor.
2. The exact four values of each channel. M2: ``_channel_of`` gives ``app``
   for each stamp, or ``_bind_request_actor`` drops the run agent.
3. A nested bind and its release keep the member. M3: ``release_tenant`` ends
   the actor. ``clear_tenant`` ends all four values. M3b: it keeps the actor
   or the stamp.
4. Each delete fills ``deleted_by``. M4: the setup statement sends no actor.
5. One session sends one setup statement. M5: the actor goes in a second one.
6. A forged header changes no actor. M6: ``actor_stamp`` keeps ``dispatch:``,
   and the actor comes from the stamp.
7. Each job names itself, under the context of a foreign member. M7: each
   writer without its bind, all of them in one run.
"""
from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections import Counter
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import db as shared
from acb_common.settings import RUN_AGENT_HEADER, RUN_TASK_HEADER
from sqlalchemy import event, text

from tests.unit import test_mcp_edge_task_writes as t
from tests.unit import test_mcp_edge_writes as w
from tests.unit.test_mcp_edge_assignees import ANN, world  # noqa: F401  (a fixture)

pytestmark = w._DB_GATE

live_app, live, redis_fake = t.live_app, t.live, t.redis_fake

MEMBER = t.MEMBER
NOBODY = ("", "", "automation", "")
OUTER = "outer@mcpwrites.test"
WF = "7a1d0000-0000-4000-8000-000000000001"
WF_ACTOR = f"system:workflow:{WF}"
LOGGED = ("pm_projects", "pm_project_grants", "pm_tasks", "pm_task_assignees",
          "pm_task_statuses", "pm_tags", "pm_task_links")
_READ = ("SELECT current_setting('app.actor', true), current_setting('app.on_behalf_of', true),"
         " current_setting('app.channel', true), current_setting('app.stamp', true)")


async def _settings(db: Any) -> tuple[str, ...]:
    return tuple((await db.execute(text(_READ))).one())


class _Stop(Exception):
    """A stub raises it when it read what the test needs."""


# ── The probe ───────────────────────────────────────────────────────────────


@pytest.fixture
def probe(live) -> Any:
    """The four settings of each write of a logged table, as ``(table, op, values)``."""
    with live.admin.begin() as c:
        c.execute(text("CREATE TABLE IF NOT EXISTS _log2_probe (id bigserial PRIMARY KEY,"
                       " tbl text, op text, actor text, behalf text, channel text, stamp text)"))
        c.execute(text("TRUNCATE _log2_probe"))
        c.execute(text(
            "CREATE OR REPLACE FUNCTION _log2_probe() RETURNS trigger LANGUAGE plpgsql"
            " SECURITY DEFINER AS $$ BEGIN INSERT INTO _log2_probe"
            " (tbl, op, actor, behalf, channel, stamp) VALUES (TG_TABLE_NAME, TG_OP,"
            " current_setting('app.actor', true), current_setting('app.on_behalf_of', true),"
            " current_setting('app.channel', true), current_setting('app.stamp', true));"
            " RETURN NULL; END $$"))
        for name in LOGGED:
            c.execute(text(f"CREATE OR REPLACE TRIGGER _log2_probe AFTER INSERT OR UPDATE"
                           f" OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION _log2_probe()"))

    def clear() -> None:
        with live.admin.begin() as c:
            c.execute(text("TRUNCATE _log2_probe"))

    def rows() -> list[tuple[str, str, tuple[str, ...]]]:
        with live.admin.begin() as c:
            return [(r[0], r[1], tuple(r[2:])) for r in c.execute(text(
                "SELECT tbl, op, actor, behalf, channel, stamp FROM _log2_probe ORDER BY id"))]

    def values(table: str = "") -> set[tuple[str, ...]]:
        return {v for tbl, _op, v in rows() if not table or tbl == table}

    yield SimpleNamespace(clear=clear, rows=rows, values=values)
    with live.admin.begin() as c:
        c.execute(text("DROP FUNCTION _log2_probe() CASCADE"))


def _task(live, title: str = "log2", **over: Any) -> str:
    return live.task(over.get("project", live.team), over.get("status", live.s.todo), title)


async def _request(live, method: str, path: str, body: Any = None, **headers: str) -> Any:
    r = await t._send(live, method, path, body=body, signed=None, headers=headers)
    assert r.status_code < 300, r.text
    return r


# ── 1. One pooled connection ────────────────────────────────────────────────


async def test_1_one_pooled_connection_never_carries_an_actor_over(live, monkeypatch) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    url = live.app_dsn.replace("postgresql+psycopg://", "postgresql+asyncpg://")
    engine = create_async_engine(url, pool_size=1, max_overflow=0)
    made = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(shared, "get_session_factory", lambda: made)
    pids: list[int] = []

    async def read(actor: str | None, **more: Any) -> tuple[str, ...]:
        token = shared.bind_tenant(live.org)
        try:
            if actor is not None:
                shared.bind_actor(actor, **more)
            async with shared.tenant_session() as db:
                pids.append((await db.execute(text("SELECT pg_backend_pid()"))).scalar())
                return await _settings(db)
        finally:
            shared.release_tenant(token)

    async def raw() -> tuple[Any, ...]:
        async with engine.connect() as c:
            pids.append((await c.execute(text("SELECT pg_backend_pid()"))).scalar())
            return tuple((await c.execute(text(_READ))).one())

    a = ("a@log2.test", "boss@log2.test", "chat", "chat:projects-assistant")
    try:
        assert await read(a[0], on_behalf_of=a[1], channel="chat", via=a[3]) == a
        assert all(v in (None, "") for v in await raw())
        assert await read("b@log2.test") == ("b@log2.test", "", "app", "")
        # A session of nobody, right after B, on the same connection.
        assert await read(None) == NOBODY
        # A failed transaction keeps nothing too.
        with contextlib.suppress(_Stop):
            token = shared.bind_tenant(live.org)
            shared.bind_actor(a[0], via=a[3])
            try:
                async with shared.tenant_session():
                    raise _Stop
            finally:
                shared.release_tenant(token)
        assert all(v in (None, "") for v in await raw())
        assert len(set(pids)) == 1, "the pool gave more than one connection"
    finally:
        await engine.dispose()


# ── 2. The values of each channel ───────────────────────────────────────────


async def test_2_a_member_in_the_app_and_in_the_chat(live, probe) -> None:
    task = _task(live)
    probe.clear()
    await _request(live, "PATCH", f"/projects/tasks/{task}", {"title": "one"})
    assert probe.values("pm_tasks") == {(MEMBER, "", "app", "")}
    probe.clear()
    await _request(live, "PATCH", f"/projects/tasks/{task}", {"title": "two"},
                   **{"X-Actor-Via": "chat:projects-assistant"})
    assert probe.values("pm_tasks") == {(MEMBER, "", "chat", "chat:projects-assistant")}


async def test_2_an_outside_agent_has_the_stamp_of_its_connection(live, probe) -> None:
    task = _task(live)
    got = await t._mcp(live, "write", "get_task", {"task_id": task})
    version = got["structuredContent"]["task"]["version"]
    probe.clear()
    done = await t._mcp(live, "write", "update_task", {
        "task_id": task, "expected_version": version, "title": "from an agent"})
    assert done["isError"] is False, done
    assert probe.values("pm_tasks") == {(MEMBER, "", "agent", t.R8_VIA)}


async def test_2_a_dispatched_run_is_the_agent_for_the_member(live, probe) -> None:
    task = _task(live)
    probe.clear()
    await _request(live, "PATCH", f"/projects/tasks/{task}", {"title": "from a run"},
                   **{RUN_AGENT_HEADER: "projects-assistant", RUN_TASK_HEADER: task})
    assert probe.values("pm_tasks") == {
        ("agent:projects-assistant", MEMBER, "agent", "dispatch:projects-assistant")}


async def test_2_a_sandbox_call_a_service_and_nobody(live, monkeypatch) -> None:
    """The branches of ``get_current_user`` with no Projects write to send."""
    from acb_auth import deps
    from acb_auth.roles import AgentScope, SandboxScope, UserContext, UserRole
    from starlette.requests import Request

    def request(**headers: str) -> Request:
        return Request({"type": "http", "method": "GET", "path": "/x", "query_string": b"",
                        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]})

    async def values(req: Request, **more: Any) -> tuple[str, ...]:
        async def go() -> tuple[str, ...]:
            token = shared.clear_tenant()
            try:
                await deps.get_current_user(request=req, **more)
                async with shared.tenant_session(live.org) as db:
                    return await _settings(db)
            finally:
                shared.release_tenant(token)
        return await t._in_scope(live, go)

    async def sandbox(_request: Any) -> UserContext:
        return UserContext(email=MEMBER, role=UserRole.EMPLOYEE, sandbox=SandboxScope(
            run_id="r", thread_id="t", phase="run", stamp="sandbox:notes:v2"))

    monkeypatch.setattr(deps, "_sandbox_user", sandbox)
    assert await values(request(**{"X-Sandbox-Capability": "msbx_x"})) == (
        MEMBER, "", "app", "sandbox:notes:v2")
    # Pin 4: the service writes as itself, and it reads as automation.
    bearer = f"Bearer {t.INTERNAL}"
    assert await values(request(), authorization=bearer) == (
        "system:internal", "", "automation", "")
    # Nobody: no credentials, and an address with no bearer (a refused call).
    assert await values(request()) == NOBODY
    forged = request(**{"X-Actor-Via": "chat:x"})
    assert await values(forged, x_user_email=MEMBER) == NOBODY
    # An outside agent, on a route with no `capture_actor_via` of its own.
    async def agent(_request: Any) -> UserContext:
        return UserContext(email=MEMBER, role=UserRole.EMPLOYEE, agent=AgentScope(
            connection_id="c", actor_via="mcp:claude.ai:x"))

    with monkeypatch.context() as mp:
        mp.setattr(deps, "_agent_user", agent)
        assert await values(request(**{"X-Actor-Via": "mcp:claude.ai:x"})) == (
            MEMBER, "", "agent", "mcp:claude.ai:x")
    # The same for a chat write of Email, Tasks or Notes, and for a run.
    signed_in = {"x_user_email": MEMBER, "authorization": bearer}
    assert await values(request(**{"X-Actor-Via": "chat:email"}), **signed_in) == (
        MEMBER, "", "chat", "chat:email")
    assert await values(request(**{RUN_AGENT_HEADER: "mira", "X-Actor-Via": "chat:x"}),
                        **signed_in) == ("agent:mira", MEMBER, "agent", "dispatch:mira")
    # A call with no request object still names the member.
    assert await values(None, x_user_email=MEMBER, authorization=bearer) == (
        MEMBER, "", "app", "")


async def test_2_an_unbound_job_says_nobody_and_automation(live) -> None:
    async def go() -> tuple[str, ...]:
        async with shared.tenant_session(live.org) as db:
            return await _settings(db)
    assert await t._in_scope(live, go) == NOBODY


async def test_2_a_value_that_postgres_refuses_becomes_empty(live) -> None:
    """The feature never fails a write. An unknown actor is honest."""
    async def go() -> list[tuple[str, ...]]:
        out = []
        for bad in ("a\x00b", "\ud800", "x" * 500):
            async with shared.acting_as(bad, via=bad), shared.tenant_session(live.org) as db:
                out.append(await _settings(db))
        return out
    got = await t._in_scope(live, go)
    assert {v[0] for v in got} == {""} and {v[3] for v in got} == {""}


# ── 3. A nested bind ────────────────────────────────────────────────────────


async def test_3_a_nested_bind_and_release_keep_the_member(live) -> None:
    async def go() -> None:
        async def now() -> tuple[str, ...]:
            async with shared.tenant_session(live.org) as db:
                return await _settings(db)

        member = (MEMBER, "", "chat", "chat:projects-assistant")
        request = shared.clear_tenant()
        shared.bind_tenant(live.org)
        shared.bind_actor(MEMBER, via=member[3])
        inner = shared.bind_tenant(live.org)
        assert await now() == member, "a nested bind is still an act of the member"
        shared.release_tenant(inner)
        assert await now() == member, "the release took the member away"
        # A job inside the request: its own name, and then the member again.
        inner = shared.bind_tenant(live.org)
        shared.bind_actor("system:job", via="")
        assert await now() == ("system:job", "", "automation", "")
        shared.release_tenant(inner)
        assert await now() == member
        # The end of the request ends the member.
        shared.release_tenant(request)
        assert await now() == NOBODY
        shared.release_tenant(request)
        shared.release_tenant(None)
        assert await now() == NOBODY and shared.current_tenant() is None

    await t._in_scope(live, go)


async def test_3_a_clear_ends_the_actor_and_the_stamp(live) -> None:
    """A refused request calls ``clear_tenant``. What it writes later has no name."""
    async def go() -> None:
        async def now() -> tuple[str, ...]:
            async with shared.tenant_session(live.org) as db:
                return await _settings(db)

        for values, back in (
            ({"on_behalf_of": MEMBER, "channel": "chat", "via": "dispatch:x"},
             ("agent:x", MEMBER, "chat", "dispatch:x")),
            ({"via": "chat:studio"}, ("agent:x", "", "agent", "chat:studio")),
        ):
            shared.bind_actor("agent:x", **values)
            assert await now() == back
            token = shared.clear_tenant()
            assert await now() == NOBODY, "the clear kept a value of the refused request"
            shared.release_tenant(token)
            assert await now() == back, "the release lost a value of the outer scope"

    await t._in_scope(live, go)


async def test_3_a_block_of_an_open_session_gives_the_member_back(live) -> None:
    """Also after an error in a savepoint, and the first error stays the error."""
    from sqlalchemy.exc import DBAPIError

    async def go() -> None:
        async with shared.acting_as(MEMBER), shared.tenant_session(live.org) as db:
            async with shared.session_actor(db, "system:github", via="github"):
                assert await _settings(db) == ("system:github", "", "automation", "github")
            assert await _settings(db) == (MEMBER, "", "app", "")
            with pytest.raises(DBAPIError, match="division by zero"):
                async with db.begin_nested(), shared.session_actor(db, "system:x"):
                    await db.execute(text("SELECT 1 / 0"))
            assert await _settings(db) == (MEMBER, "", "app", "")
        with pytest.raises(DBAPIError, match="division by zero"):
            async with shared.tenant_session(live.org) as db, shared.session_actor(db, "system:x"):
                await db.execute(text("SELECT 1 / 0"))

    await t._in_scope(live, go)


# ── 4. The tombstone ────────────────────────────────────────────────────────


async def test_4_each_delete_fills_deleted_by(live) -> None:
    one, two, three = _task(live), _task(live), _task(live)
    project = live.seeder.project("Log2 cascade", in_space=True)
    # MEMBER leads the project, so the member may delete it (D-OP-12).
    live.seeder.one("UPDATE pm_projects SET created_by = :m WHERE id = CAST(:p AS uuid)"
                    " RETURNING id", m=MEMBER, p=project)
    lane = live.seeder.status(project, "To do", "todo", 0)
    inside = _task(live, project=project, status=lane)
    for task in (one, two, three):
        live.seeder.one("UPDATE pm_tasks SET created_by = :m WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", m=MEMBER, t=task)
    await _request(live, "DELETE", f"/projects/tasks/{one}")
    await _request(live, "POST", "/projects/tasks/bulk",
                   {"task_ids": [two, three], "action": "delete"})
    await _request(live, "DELETE", f"/projects/nodes/{project}")
    with live.admin.begin() as c:
        got = {str(r[0]): r[1] for r in c.execute(text(
            "SELECT task_id, deleted_by FROM pm_task_tombstones"
            " WHERE task_id = ANY(CAST(:ids AS uuid[]))"),
            {"ids": [one, two, three, inside]})}
    assert got == dict.fromkeys((one, two, three, inside), MEMBER)


# ── 5. The cost ─────────────────────────────────────────────────────────────


async def test_5_one_session_sends_one_setup_statement(live) -> None:
    async def go() -> list[str]:
        sent: list[str] = []
        shared.get_session_factory()
        engine = shared._ENGINE.sync_engine

        def note(_c: Any, _cur: Any, sql: str, *_a: Any) -> None:
            sent.append(sql)

        event.listen(engine, "before_cursor_execute", note)
        try:
            async with shared.acting_as(MEMBER), shared.tenant_session(live.org) as db:
                await db.execute(text("SELECT 1"))
        finally:
            event.remove(engine, "before_cursor_execute", note)
        return sent

    sent = await t._in_scope(live, go)
    assert len(sent) == 2 and sent[1] == "SELECT 1", sent
    assert sent[0].startswith("SELECT set_config('app.tenant_id', $1")
    assert sent[0].count("set_config(") == 5


# ── 6. A forged header ──────────────────────────────────────────────────────


@pytest.mark.parametrize(("header", "want"), [
    ("dispatch:x", (MEMBER, "", "app", "")),
    (" DISPATCH:X ", (MEMBER, "", "app", "")),
    ("system:github", (MEMBER, "", "app", "system:github")),
    ("github", (MEMBER, "", "app", "github")),
    ("whatsapp", (MEMBER, "", "app", "whatsapp")),
    ("agent:x", (MEMBER, "", "app", "agent:x")),
    ("ann@mcpwrites.test", (MEMBER, "", "app", "")),
    ("chat:x' || current_user", (MEMBER, "", "app", "")),
])
async def test_6_a_forged_stamp_changes_no_actor(live, probe, header, want) -> None:
    task = _task(live)
    probe.clear()
    await _request(live, "PATCH", f"/projects/tasks/{task}", {"title": "forged"},
                   **{"X-Actor-Via": header, "X-On-Behalf-Of": ANN, "X-Actor": ANN,
                      "X-Channel": "import"})
    assert probe.values("pm_tasks") == {want}


# ── 7. The jobs ─────────────────────────────────────────────────────────────


def _peek(seen: list, result: Any = None, *, at: int | None = 0, stop: bool = False) -> Any:
    """A stub of the last step of a job. It reads the session at argument *at*."""
    async def stub(*args: Any, **_kwargs: Any) -> Any:
        if at is None:
            async with shared.tenant_session() as db:
                seen.append(await _settings(db))
        else:
            seen.append(await _settings(args[at]))
        if stop:
            raise _Stop
        return result
    return stub


async def _const(value: Any) -> Any:
    return value


def _always(value: Any) -> Any:
    return lambda *_a, **_k: _const(value)


async def _job_github_issue(live, mp, seen) -> None:
    from gateway import github_issues as m

    mp.setattr(m, "_REPO_LOCK_SQL", "SELECT 'acme/w' AS full_name, now() AS enabled_at")
    mp.setattr(m, "_ISSUE_PEEK_SQL", "SELECT 1 AS task_id WHERE false")
    mp.setattr(m, "_may_create", lambda *_a: True)
    mp.setattr(m, "_create", _peek(seen, m.IssueOutcome(org=live.org, word="created")))
    issue = m.Issue(number=1, title="t", body=None, state="open", labels=frozenset(),
                    updated_at=datetime.now(UTC), created_at=datetime.now(UTC))
    async with shared.tenant_session(live.org) as db:
        await m.apply_issue(db, live.org, installation_id=1, repo_id=1, issue=issue)
        seen.append(("back", (await _settings(db))[0]))


async def _job_wa_row(live, mp, seen) -> None:
    from gateway.routes.whatsapp import org_handover as m

    mp.setattr(m, "_apply_rules", _peek(seen))
    await m.handle_row(live.org, SimpleNamespace(id="1"))


async def _job_wa_fallback(live, mp, seen) -> None:
    from gateway.routes.whatsapp import org_handover as m

    mp.setattr(m, "_apply_fallback", _peek(seen))
    await m._fallback(m.FlowStart(live.org, "1", "2", "3", "4"))


async def _job_mail_health(live, mp, seen) -> None:
    from gateway import github_issues
    from gateway import mail_health as m
    from gateway.routes.projects import intake

    mp.setattr(github_issues, "intake_refusal", lambda _p: None)
    mp.setattr(intake, "capture_task_in", _peek(seen, stop=True))
    got = await m.file_findings(m.Target(live.org, live.team), live.org,
                                [m.Finding("acc", "microsoft", "duplicate", 1)],
                                datetime.now(UTC))
    assert got.failed == 1


async def _job_tool_failures(live, mp, seen) -> None:
    from gateway.failures import sync as m

    mp.setattr(m, "_sync_one", _peek(seen, "made"))
    counts: dict[str, int] = {}
    await m._rows(SimpleNamespace(org=live.org), [SimpleNamespace(fingerprint="f")], m.Lanes(),
                  {}, None, datetime.now(UTC), counts)
    assert counts == {"made": 1}


async def _job_workflow_patch(live, mp, seen) -> None:
    from gateway.routes.workflows import service as m

    await m._pm_task_updater(WF, live.org)(_task(live, "before"), {"title": "after"})


async def _job_workflow_sweep(live, mp, seen) -> None:
    from gateway.routes.projects import automation
    from gateway.routes.workflows import service as m

    mp.setattr(automation, "run_lifecycle_sweep", _peek(seen, {}))
    await m._pm_lifecycle_sweeper(WF, live.org)()


async def _job_workflow_park(live, mp, seen) -> None:
    from gateway.routes.projects import decisions
    from gateway.routes.workflows import park as m

    mp.setattr(decisions, "ask_decision", _always({"id": str(uuid.uuid4())}))
    mp.setattr(m, "_insert_pause", _always(None))
    async with shared.tenant_session(live.org) as db:
        await m.park_with_decision(
            db, organization_id=live.org, owner=ANN, workflow_id=WF, workflow_name="W",
            run_id=str(uuid.uuid4()), node_id="n", node_label="Gate", snapshot={})
        seen.append(("back", (await _settings(db))[0]))


async def _job_human_step(live, mp, seen) -> None:
    from gateway.routes.workflows import human_step as m

    mp.setattr(m, "step_config", lambda *_a: {"assignee": ANN})
    mp.setattr(m, "step_person", lambda _a: ANN)
    mp.setattr(m, "task_values", lambda **_k: {"title": "Step", "source": "automation"})
    mp.setattr(m, "_INSERT_PAUSE", "SELECT 1")
    async with shared.tenant_session(live.org) as db:
        await m.open_step(db, organization_id=live.org, workflow_id=WF, workflow_name="W",
                          run_id="r", node_id="n", snapshot={})
        seen.append(("back", (await _settings(db))[0]))


def _channel_stubs(mp: Any) -> Any:
    from gateway.routes.workflows import channel_post as m
    from gateway.team_channels import posts, store

    mp.setattr(posts, "claim_report", _always(True))
    mp.setattr(store, "resolve_channel", _always(None))
    mp.setattr(m, "swept_post", _always(None))
    mp.setattr(m, "_computed_row", _always(False))
    mp.setattr(m, "report_sent_detail", lambda *_a, **_k: "detail")
    mp.setattr(m.park, "bump_owner_my_day", _always(None))
    return m


async def _job_post_report(live, mp, seen) -> None:
    m = _channel_stubs(mp)
    await m._report_sent(
        SimpleNamespace(organization_id=live.org, workflow_id=WF, run_id="r", node_id="n",
                        reader=ANN), SimpleNamespace(channel_id="c", text="hello"))


async def _job_post_report_sweep(live, mp, seen) -> None:
    m = _channel_stubs(mp)
    row = SimpleNamespace(id="1", run_id="r", node_id="n", workflow_id=WF, reader=ANN,
                          organization_id=live.org, channel_id="c", state="sent")
    async with shared.tenant_session(live.org) as db:
        assert await m.report_open_post(db, row) is True


async def _job_post_set_back(live, mp, seen) -> None:
    from gateway.team_channels import post_levels

    m = _channel_stubs(mp)
    mp.setattr(post_levels, "set_back", _always(object()))
    async with shared.tenant_session(live.org) as db:
        assert await m.set_back(db, workflow_id=WF, workflow_name="W", node_id="n", owner=ANN,
                                reason="scope_changed")


async def _job_post_offer(live, mp, seen) -> None:
    from gateway.routes.workflows import channel_post_offer as m
    from gateway.team_channels import posts

    mp.setattr(posts, "recent_posts", _peek(seen, []))
    assert await m._offer(org=live.org, workflow_id=WF, node_id="n", gate="g", digest="d",
                          channel_id="c", text="t") is None


async def _job_record_loss(live, mp, seen) -> None:
    from gateway.routes.workflows import record_loss as m
    from gateway.studio import access

    mp.setattr(m, "_APPS_SQL", f"SELECT 'a' AS app, '{ANN}' AS owner_email")
    mp.setattr(access, "members_studio_state", _always({}))
    mp.setattr(access, "member_reads_state", _peek(seen, None))
    assert await m._tell(live.org, WF) == 0


async def _job_channel_act(live, mp, seen) -> None:
    from gateway.routes.projects import decisions
    from gateway.team_channels import acts as m
    from gateway.team_channels import read_scope, run_tools

    mp.setattr(m, "acts_allowed", lambda _o: True)
    # This org has no channel. The act asks for it first, and if a run may open there.
    mp.setattr(m, "resolve_channel", _always(SimpleNamespace()))
    mp.setattr(run_tools, "is_open", _always(True))
    mp.setattr(decisions, "decisions_allowed", lambda _o: True)
    mp.setattr(read_scope, "channel_read_scope",
               _always(SimpleNamespace(reason=None, actions=[m.CREATE_TASK])))
    mp.setattr(read_scope, "_has_permission", _always(True))
    mp.setattr(decisions, "ask_decision", _always({"id": str(uuid.uuid4())}))
    mp.setattr(m, "_INSERT_SQL", "SELECT 1")
    run = SimpleNamespace(asker=ANN, organization_id=live.org, channel_id=str(uuid.uuid4()))
    async with shared.tenant_session(live.org) as db:
        assert await m.park_act(db, run, title="A task") is not None
        seen.append(("back", (await _settings(db))[0]))


async def _job_channel_settle(live, mp, seen) -> None:
    from gateway.routes.workflows import park
    from gateway.team_channels import settle as m

    act = {"id": str(uuid.uuid4()), "organization_id": live.org, "asker": ANN}
    mp.setattr(m, "read_decision",
               _always(SimpleNamespace(organization_id=live.org, decider=ANN)))
    mp.setattr(park, "outcome_of", lambda _d: park.RESUME)
    mp.setattr(m.acts, "claim_parked_act", _always(act))
    mp.setattr(m.acts, "finish_act", _always(True))
    mp.setattr(m, "_make_task", _peek(seen, "task"))
    async with shared.tenant_session(live.org) as db:
        assert (await m.settle_act(db, live.org, act)).state == m.acts.DONE
        seen.append(("back", (await _settings(db))[0]))


async def _job_import(live, mp, seen) -> None:
    from gateway.routes.projects import import_writer as m
    from gateway.routes.projects import imports

    row = SimpleNamespace(state="applying", progress={"lease": "L"}, created_by=ANN,
                          mapping={}, source="clickup", files=[])
    mp.setattr(imports, "_load_run", _always(row))
    mp.setattr(imports, "_read_files", lambda *_a: [])
    mp.setattr(imports, "_parse", _always(None))
    mp.setattr(m, "resolve_visibility_for", _peek(seen, stop=True))
    # In its own task, as `start` runs it.
    with pytest.raises(_Stop):
        await asyncio.create_task(m.apply_run(live.org, str(uuid.uuid4()), "L"))


async def _job_import_discard(live, mp, seen) -> None:
    from gateway.routes.projects import imports as m

    mp.setattr(m, "resolve_visibility", _peek(seen, stop=True))
    with pytest.raises(_Stop):
        await m.discard_import_run.__wrapped__(str(uuid.uuid4()), user=SimpleNamespace())


async def _job_email_loop(live, mp, seen) -> None:
    from email_ingestion import scheduler as m

    mp.setattr(m, "_wait_out_sign_in", _always(None))
    mp.setattr(m, "_sync_account", _peek(seen, {"gone": True}, at=None))
    await m._account_sync_loop("acc", 60, organization_id=live.org)


async def _job_email_webhook(live, mp, seen) -> None:
    from email_ingestion import scheduler
    from gateway.routes.email.transport import sync as m

    mp.setattr(scheduler, "_sync_account", _peek(seen, {}, at=None))
    await m._webhook_sync("acc", live.org)


async def _job_email_rethread(live, mp, seen) -> None:
    from email_ingestion import imap_threads

    import scripts.rethread_imap_mail as m

    mp.setattr(imap_threads, "count_unread", _always(0))
    mp.setattr(imap_threads, "join_threads", _peek(seen, {}))
    await m.run_mailbox(live.org, "acc", apply=False, max_mails=0)


async def _job_epic_tag(live, mp, seen) -> None:
    from gateway.routes.projects import epic_tag_move as m

    live.seeder.one("INSERT INTO pm_task_types (project_id, name, is_epic, organization_id)"
                    " VALUES (CAST(:p AS uuid), 'Epic', true, CAST(:o AS uuid))"
                    " ON CONFLICT DO NOTHING RETURNING id",
                    p=live.seeder.root(live.team), o=live.org)
    live.seeder.one("UPDATE pm_tasks SET tags = ARRAY['epic'] WHERE id = CAST(:t AS uuid)"
                    " RETURNING id", t=_task(live))
    live.probe.clear()
    assert (await m.move_org(live.org))["moved"] == 1


async def _job_member_switch(live, mp, seen) -> None:
    from gateway.routes.projects import flags
    from gateway.routes.projects import member_switch as m

    mp.setattr(flags, "project_members_allowed", lambda _o: True)
    got = await m.switch_org(live.org, ran_by=ANN, apply=True)
    assert live.probe.rows(), "the switch wrote nothing"
    await m.undo_switch(live.org, got["run_id"], ran_by=ANN)


async def _job_notes(live, mp, seen) -> None:
    from gateway.routes.notes import dispatch as m
    from gateway.routes.notes import live as notes_live

    mp.setattr(notes_live, "job_meeting_org", _always(live.org))
    mp.setattr(m, "auto_dispatch_allowed", lambda _o: True)
    mp.setattr(m, "_load_meeting", _peek(seen, None))
    await m.auto_dispatch("m1", OUTER)


async def _job_whatsapp_bot(live, mp, seen) -> None:
    from gateway.routes.whatsapp_channel import bot_run as m
    from gateway.routes.whatsapp_channel import views

    mp.setattr(views, "member_context", _always(SimpleNamespace(email=ANN)))
    mp.setattr(views, "run", _peek(seen, SimpleNamespace(ui=[]), at=None))
    assert await m._quick_view(m.RunRequest("1", live.org, ANN, "w", "x", "c"), "tasks")


def _operator_stubs(live, mp) -> Any:
    from acb_auth import offboard
    from gateway.routes import operator as m

    mp.setattr(m, "_require_operator_token", lambda *_a: None)
    mp.setattr(m, "_take_ticket", _always(None))
    mp.setattr(m, "_member_door_org_id", _always(live.org))
    mp.setattr(offboard, "organization_id_for_slug", _always(live.org))
    mp.setattr(m, "find_member", _always({"email": ANN}))
    return m


async def _job_operator_remove(live, mp, seen) -> None:
    m = _operator_stubs(live, mp)
    mp.setattr(m, "remove_member_rows", _peek(seen, stop=True))
    with pytest.raises(_Stop):
        await m.remove_organization_member("acme", ANN, confirm=ANN, mode="remove")


async def _job_operator_purge(live, mp, seen) -> None:
    m = _operator_stubs(live, mp)
    mp.setattr(m, "purge_member_rows", _peek(seen, stop=True))
    with pytest.raises(_Stop):
        await m.remove_organization_member("acme", ANN, confirm=ANN, mode="purge")


async def _job_operator_org_purge(live, mp, seen) -> None:
    """The real purge opens the session. The callback stops it before a delete."""
    m = _operator_stubs(live, mp)
    mp.setattr(m, "plan_org_teardown", _peek(seen, stop=True))
    # The scope of the request, as `TenantScopeMiddleware` opens and ends it.
    scope = shared.clear_tenant()
    with pytest.raises(m.HTTPException, match="rolled back"):
        await m.purge_organization("acme", confirm="acme")
    shared.release_tenant(scope)


GITHUB = ("system:github", "", "automation", "github")
WHATSAPP = ("system:whatsapp", "", "automation", "whatsapp")
OPERATOR = ("system:operator", "", "automation", "")
FLOW = (WF_ACTOR, "", "automation", "")
EMAIL = ("system:email", "", "automation", "")
JOBS: list[tuple[Any, tuple[str, ...]]] = [
    (_job_github_issue, GITHUB),
    (_job_wa_row, WHATSAPP),
    (_job_wa_fallback, WHATSAPP),
    (_job_mail_health, ("system:mail_health", "", "automation", "")),
    (_job_tool_failures, ("system:tool-failures", "", "automation", "")),
    (_job_workflow_patch, FLOW),
    (_job_workflow_sweep, FLOW),
    (_job_workflow_park, FLOW),
    (_job_human_step, FLOW),
    (_job_post_report, FLOW),
    (_job_post_report_sweep, FLOW),
    (_job_post_set_back, FLOW),
    (_job_post_offer, FLOW),
    (_job_record_loss, FLOW),
    (_job_channel_act, (ANN, "", "chat", "")),
    (_job_channel_settle, (ANN, "", "automation", "")),
    (_job_import, (ANN, "", "import", "")),
    (_job_import_discard, (OUTER, "", "import", "chat:outer")),
    (_job_email_loop, EMAIL),
    (_job_email_webhook, EMAIL),
    (_job_email_rethread, EMAIL),
    (_job_epic_tag, ("system:sp7-epic-tag", "", "automation", "")),
    (_job_member_switch, (ANN, "", "automation", "")),
    (_job_notes, ("system:notes", "", "automation", "")),
    (_job_whatsapp_bot, (ANN, "", "chat", "")),
    (_job_operator_remove, OPERATOR),
    (_job_operator_purge, OPERATOR),
    (_job_operator_org_purge, OPERATOR),
]


@pytest.mark.parametrize(("job", "want"), JOBS,
                         ids=[job.__name__.removeprefix("_job_") for job, _want in JOBS])
async def test_7_each_job_gives_its_name(live, probe, monkeypatch, job, want) -> None:
    """Pin 5: a task that ``create_task`` starts holds the member of a request.
    So each job runs under the actor of a foreign member here. It gives its own
    name, and the member is back at its end."""
    live.probe = probe
    seen: list[Any] = []

    async def go() -> None:
        shared.bind_tenant(live.org)
        shared.bind_actor(OUTER, via="chat:outer")
        probe.clear()
        await job(live, monkeypatch, seen)
        after = shared.current_actor()
        assert (after["actor"], after["channel"], after["stamp"]) == (OUTER, "chat", "chat:outer")

    await t._in_scope(live, go)
    backs = [v for v in seen if v[0] == "back"]
    assert all(v[1] == OUTER for v in backs), "the open session kept the name of the job"
    read = [v for v in seen if v[0] != "back"]
    # A test of the setup (`_task`) writes as the admin, with no tenant session.
    written = {v for v in probe.values() if v[2]}
    assert read or written, "the job wrote nothing, so this test proves nothing"
    assert Counter([*read, *written]).keys() == {want}


async def test_7_the_merge_rule_writes_as_github(live, probe) -> None:
    """The real rule of a merged pull request: the move of the task is GitHub's."""
    from gateway.routes.projects import github_merge as m

    project = live.seeder.project("Log2 merge", in_space=True)
    todo = live.seeder.status(project, "To do", "todo", 0)
    done = live.seeder.status(project, "Done", "done", 1)
    task = _task(live, project=project, status=todo)
    ids = {"o": live.org, "t": task}
    live.seeder.one("INSERT INTO pm_agent_runs (organization_id, task_id, member_email,"
                    " client_via, status, started_by, created_at) VALUES (CAST(:o AS uuid),"
                    " CAST(:t AS uuid), :e, 'mcp:claude-code', 'completed', :e,"
                    " now() - interval '1 hour') RETURNING id", e=MEMBER, **ids)
    live.seeder.one("INSERT INTO pm_task_refs (organization_id, task_id, kind, provider, ref,"
                    " url, state, via, created_by) VALUES (CAST(:o AS uuid), CAST(:t AS uuid),"
                    " 'pull_request', 'github', 'acme/w#1', 'https://github.com/acme/w/pull/1',"
                    " 'merged', 'ui', :e) RETURNING id", e=MEMBER, **ids)
    probe.clear()

    async def go() -> None:
        async with shared.acting_as(OUTER, via="chat:outer"), shared.tenant_session(live.org) as db:
            got = await m.on_merged(db, live.org, "acme/w#1", datetime.now(UTC), "octo")
            assert got.moved == [task]
            assert (await _settings(db))[0] == OUTER

    await t._in_scope(live, go)
    assert str(t._row(live, task).status_id) == done
    assert probe.values("pm_tasks") == {GITHUB}
