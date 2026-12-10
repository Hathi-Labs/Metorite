"""FORGE-W4 (task 5993), R8: the chat tools of an agent start, on the real
gateway and a real database.

Spec: ``project-docs/specs/metorite_forge.md`` §11.5. The hermetic half, with
the threat tests, is ``test_start_agent_tool.py``.

The real gateway app on a promoted catalog of its own, as a NON-privileged
role. The member acts through the skill's own client, with the internal bearer
and ``X-User-Email``, as a chat does in production.

What a fake cannot prove, and this file does:

* the start route reads a call of the chat as the MEMBER (``_agent_via`` gives
  None). So it takes a connection and an instruction, it makes a queued run of
  that member on that connection, and the instruction is its first prompt;
* the connections route answers a call of the chat, with only the member's own
  rows;
* ``sessions=true`` keeps the open runs and the runs of 24 hours, and no older
  one, and no run of another member;
* the stop of the chat moves the run, and a start while a run is open writes
  nothing;
* a new task and its agent are one act, and a declined card writes no row.

Run (a private pgvector database, one R8 suite at a time)::

    TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:PORT/acb_w4 \\
        uv run pytest tests/unit/test_start_agent_tool_r8.py -v -rs

**The mutations (R7).** Each one turned the named test red. Commit first.

* D1. ``agent_runs.py`` ``_SESSIONS_SQL``: drop the ``ended_at`` arm.
  ``test_r8_the_sessions_are_the_open_ones_and_those_of_one_day``.
* D2. ``agent_runs.py`` ``_SESSIONS_SQL``: drop the whole clause.
  The same test.
* D3. ``agent_starts.py`` ``_holder``: return ``""``.
  ``test_r8_a_second_start_on_a_held_task_writes_nothing``.
"""

from __future__ import annotations

import types
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_common import get_settings
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w
from tests.unit._projects_agent_fakes import approve, deny

pytestmark = w._DB_GATE

MEMBER = w.MEMBER
_APP_ROLE = "acb_app_forgew4"
_APP_PW = "forgew4_scratch_pw"


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog: one member with two connections, another
    member with one, and one project."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_forgew4"
    w._clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                       "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))

    org = str(uuid.uuid4())
    with eng.begin() as c:
        c.execute(text("INSERT INTO organization (id, slug, display_name) "
                       "VALUES (:id, 'forgew4', 'forgew4')"), {"id": org})
    a = w._Seeder(eng, org)
    a.number = 599_300
    a.member(MEMBER, ["feature:projects"])
    team = a.project("Team", in_space=True)
    doing = a.status(team, "Doing", "in_progress", 1)
    a.status(team, "To do", "todo", 0)
    world_ = SimpleNamespace(admin=eng, org=org, seeder=a, team=team, doing=doing, c={}, tok={})
    world_.c["write"], world_.tok["write"] = a.connection(scopes=w.WRITE_SCOPES)
    world_.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield world_

    eng.dispose()
    w._drop_database(admin_url, dedicated)


redis_fake = tw.redis_fake
live_app = tw.live_app
live = tw.live


@pytest.fixture
def on(live, monkeypatch):
    """The real gateway with agent runs on, and the flag of the chat on. The
    wall of the own chat is held by the hermetic file, so it stands open here."""
    from skill_projects import agent_starts

    settings = get_settings()
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.setattr(agent_starts, "_closed", lambda **_kw: "")
    return live


# ── Helpers ─────────────────────────────────────────────────────────────────


async def _chat(world, monkeypatch, act) -> Any:
    """The member in the chat: the tools through their own two clients."""
    import skill_projects.client as client
    from acb_skills import integrations_admin_tools as ia
    from gateway.main import app as gateway_app

    real = httpx.AsyncClient
    fake = types.SimpleNamespace(
        AsyncClient=lambda **kw: real(transport=httpx.ASGITransport(app=gateway_app), **kw),
        TransportError=httpx.TransportError, HTTPError=httpx.HTTPError, Response=httpx.Response)
    monkeypatch.setattr(client, "httpx", fake)
    monkeypatch.setattr(client, "gateway_url", lambda: "http://gateway.test")
    monkeypatch.setattr(client, "current_user_email", lambda: MEMBER)
    monkeypatch.setattr(ia, "httpx", fake)
    monkeypatch.setattr(ia, "_gateway_url", lambda: "http://gateway.test")
    monkeypatch.setattr(ia, "_current_user_email", lambda: MEMBER)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", tw.INTERNAL)
    return await tw._in_scope(world, act)


def _rows(world, sql: str, **params: Any) -> list[Any]:
    with world.admin.begin() as c:
        return list(c.execute(text(sql), params))


def _runs_of(world, task: str) -> list[Any]:
    return _rows(world, "SELECT * FROM pm_agent_runs WHERE task_id = CAST(:t AS uuid)"
                        " ORDER BY created_at", t=task)


def _start(world, task: str, **kw: Any):
    from skill_projects import start_agent

    return lambda: start_agent("Find the cause.\nFix it.", task=task,
                               place=world.c["write"], **kw)


# ── The acceptance ──────────────────────────────────────────────────────────


async def test_r8_a_start_of_the_chat_is_a_start_of_the_member(on, monkeypatch) -> None:
    """``_agent_via`` is None for a call of the chat. A signed agent that sends
    a ``connection_id`` gets 422, and a member that sends none gets 422. So a
    queued run on the named connection proves the branch."""
    task = on.seeder.task(on.team, on.doing, "W4 start")
    asked = approve(monkeypatch)
    said = await _chat(on, monkeypatch, _start(on, task))
    assert said.startswith("Asked "), said
    assert len(asked) == 1 and "«Find the cause. Fix it.»" in asked[0]["context"]
    (run,) = _runs_of(on, task)
    assert run.status == "created" and run.started_by == MEMBER and run.member_email == MEMBER
    assert str(run.connection_id) == on.c["write"]
    assert run.client_via.startswith("mcp:")
    assert str(run.organization_id) == on.org
    (prompt,) = _rows(on, "SELECT type, content, actor FROM pm_agent_run_activities"
                          " WHERE run_id = :r", r=run.id)
    assert prompt.type == "prompt" and prompt.content["body"] == "Find the cause.\nFix it."
    assert prompt.actor == MEMBER
    assert f"run_id: {run.id}" in said


async def test_r8_a_declined_card_writes_no_row(on, monkeypatch) -> None:
    from skill_projects import start_agent

    task = on.seeder.task(on.team, on.doing, "W4 declined")
    deny(monkeypatch)
    assert (await _chat(on, monkeypatch, _start(on, task))).startswith("Declined:")
    assert _runs_of(on, task) == []
    await _chat(on, monkeypatch, lambda: start_agent(
        "Do it", new_task_title="W4 never made", project=on.team, place=on.c["write"]))
    assert _rows(on, "SELECT 1 FROM pm_tasks WHERE title = 'W4 never made'") == []


async def test_r8_a_second_start_on_a_held_task_writes_nothing(on, monkeypatch) -> None:
    """D3. The route would put the second instruction on the open session."""
    task = on.seeder.task(on.team, on.doing, "W4 held")
    asked = approve(monkeypatch)
    await _chat(on, monkeypatch, _start(on, task))
    said = await _chat(on, monkeypatch, _start(on, task))
    assert "already works on this task" in said and len(asked) == 1
    (run,) = _runs_of(on, task)
    assert len(_rows(on, "SELECT 1 FROM pm_agent_run_activities WHERE run_id = :r",
                     r=run.id)) == 1


async def test_r8_one_card_makes_the_task_and_starts_the_agent(on, monkeypatch) -> None:
    from skill_projects import start_agent

    asked = approve(monkeypatch)
    said = await _chat(on, monkeypatch, lambda: start_agent(
        "Build it", new_task_title="W4 price page", project=on.team, place=on.c["write"]))
    assert len(asked) == 1 and said.startswith("Asked "), said
    (task,) = _rows(on, "SELECT id, project_id FROM pm_tasks WHERE title = 'W4 price page'")
    assert str(task.project_id) == on.team
    (run,) = _runs_of(on, str(task.id))
    assert run.status == "created" and str(run.connection_id) == on.c["write"]


async def test_r8_the_places_are_the_members_own_connections(on, monkeypatch) -> None:
    """The route answers a call of the chat, and it never shows the connection
    of another member."""
    from skill_projects import agent_places

    with on.admin.begin() as c:
        other = str(c.execute(text(
            "INSERT INTO agent_connection (organization_id, member_email, client_id,"
            " client_name, client_origin, scopes, include_personal, expires_at)"
            " VALUES (CAST(:o AS uuid), 'other@forgew4.test', 'https://client.example/meta.json',"
            " 'Other', :origin, CAST(:s AS text[]), true, now() + interval '1 day')"
            " RETURNING id"), {"o": on.org, "origin": w.ORIGIN,
                               "s": list(w.WRITE_SCOPES)}).scalar())
    said = await _chat(on, monkeypatch, agent_places)
    assert on.c["write"] in said and other not in said and "Other" not in said, said


async def test_r8_the_sessions_are_the_open_ones_and_those_of_one_day(on, monkeypatch) -> None:
    """D1 and D2."""
    from skill_projects import agent_sessions

    approve(monkeypatch)
    ids: dict[str, str] = {}
    for name in ("open", "today", "old", "theirs"):
        task = on.seeder.task(on.team, on.doing, f"W4 session {name}")
        await _chat(on, monkeypatch, _start(on, task))
        (run,) = _runs_of(on, task)
        ids[name] = str(run.id)
    with on.admin.begin() as c:
        for name, ago in (("today", "2 hours"), ("old", "25 hours")):
            c.execute(text(
                "UPDATE pm_agent_runs SET status = 'completed', session_key = NULL,"
                f" ended_at = now() - interval '{ago}' WHERE id = CAST(:r AS uuid)"),
                {"r": ids[name]})
        c.execute(text("UPDATE pm_agent_runs SET member_email = 'other@forgew4.test'"
                       " WHERE id = CAST(:r AS uuid)"), {"r": ids["theirs"]})
    said = await _chat(on, monkeypatch, agent_sessions)
    assert f"run_id: {ids['open']}" in said and f"run_id: {ids['today']}" in said, said
    assert ids["old"] not in said and ids["theirs"] not in said
    assert "«W4 session open»" in said and "«Team»" in said
    assert said.index(ids["today"]) < said.index(ids["open"]), "newest first"


async def test_r8_a_stop_of_the_chat_is_the_stop_of_the_app(on, monkeypatch) -> None:
    from skill_projects import stop_agent

    task = on.seeder.task(on.team, on.doing, "W4 stop")
    approve(monkeypatch)
    await _chat(on, monkeypatch, _start(on, task))
    (run,) = _runs_of(on, task)
    said = await _chat(on, monkeypatch, lambda: stop_agent(str(run.id)))
    assert said.startswith("Asked ") and "to stop" in said, said
    (run,) = _runs_of(on, task)
    assert run.status == "stopping"
    last = _rows(on, "SELECT type, signal, content FROM pm_agent_run_activities"
                     " WHERE run_id = :r ORDER BY seq DESC LIMIT 1", r=run.id)[0]
    assert last.type == "prompt" and last.signal == "stop"
    assert last.content["body"] == "Stop requested."
    again = await _chat(on, monkeypatch, lambda: stop_agent(str(run.id)))
    assert "asked to stop already" in again


async def test_r8_the_session_of_another_member_stays(on, monkeypatch) -> None:
    """The route lets each member who sees the task stop a run. The chat does not."""
    from skill_projects import stop_agent

    task = on.seeder.task(on.team, on.doing, "W4 theirs")
    asked = approve(monkeypatch)
    await _chat(on, monkeypatch, _start(on, task))
    (run,) = _runs_of(on, task)
    with on.admin.begin() as c:
        c.execute(text("UPDATE pm_agent_runs SET member_email = 'other@forgew4.test'"
                       " WHERE id = :r"), {"r": run.id})
    before = len(asked)
    said = await _chat(on, monkeypatch, lambda: stop_agent(str(run.id)))
    assert "your own" in said and len(asked) == before
    (run,) = _runs_of(on, task)
    assert run.status == "created"
