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
* a new task and its agent are one act, and a declined card writes no row;
* the search of the real route: a closed task never takes a start, and a hit in
  a description gives a question;
* a task that moved while the card was open gets no start;
* the ``place`` of the real connections route (FORGE-W3) picks the machine, and
  the sessions have the name that the server makes;
* READY-1d (§21.8, Y12): with ``FORGE_READY_ORGS`` on, the chat says the sentence
  and the step of the route, word for word, and it starts at a ready machine only.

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
* D4. ``agent_starts.py`` ``_closed_hit``: return False, and ``_open_task``: take
  each task. ``test_r8_a_closed_task_never_takes_a_start``.
* D5. ``agent_starts.py``: raise ``_DESCRIPTION_RANK`` to 9.
  ``test_r8_a_hit_in_a_description_only_gives_a_question``.
* D6. ``agent_starts.py`` ``start_agent``: drop the read after the press.
  ``test_r8_a_task_that_changed_while_the_card_was_open_gets_no_start``.
* D7. ``agent_starts.py`` ``_place_of``: take a row with ``offer`` false, or
  ``_pick_place``: take a machine that is off.
  ``test_r8_the_place_of_the_real_route_picks_the_machine``.
* D8. ``agent_runs.py`` ``_name_sessions``: name the rows of each read.
  ``test_r8_the_sessions_are_the_open_ones_and_those_of_one_day``.
* D9. ``agent_starts.py`` ``_why_not``: drop the step.
  ``test_r8_the_chat_says_the_sentence_of_the_route``.
* D10. ``agent_starts.py`` ``_Target.work``: return ``{}``. The same test, in the
  case of the folder.
* D11. ``agent_starts.py`` ``_moved``: return ``""``.
  ``test_r8_a_machine_that_filled_up_while_the_card_was_open_gets_nothing``.
* D12. ``client.py`` ``_next_step``: return None.
  ``test_r8_the_refusal_of_the_press_has_the_words_of_the_list``.
"""

from __future__ import annotations

import json
import types
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from skill_projects.agent_starts import SENT_FIRST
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
    done = a.status(team, "Done", "done", 2)
    world_ = SimpleNamespace(admin=eng, org=org, seeder=a, team=team, doing=doing, done=done,
                             c={}, tok={})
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
    assert len(asked) == 1
    assert "instruction 2: «Find the cause.»\ninstruction 3: «Fix it.»" in asked[0]["context"]
    assert "task status: «Doing»" in asked[0]["context"]
    (run,) = _runs_of(on, task)
    assert run.status == "created" and run.started_by == MEMBER and run.member_email == MEMBER
    assert str(run.connection_id) == on.c["write"]
    assert run.client_via.startswith("mcp:")
    assert str(run.organization_id) == on.org
    (prompt,) = _rows(on, "SELECT type, content, actor FROM pm_agent_run_activities"
                          " WHERE run_id = :r", r=run.id)
    assert prompt.type == "prompt"
    assert prompt.content["body"] == f"{SENT_FIRST}\nFind the cause.\nFix it."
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


async def test_r8_a_closed_task_never_takes_a_start(on, monkeypatch) -> None:
    """D4. The search of the route gives a done task too, and the read by id
    gives an archived one. The tool takes neither."""
    title = "W4 quartz pump"
    asked = approve(monkeypatch)
    done = on.seeder.task(on.team, on.done, title)
    filed = on.seeder.task(on.team, on.doing, f"{title} filed")
    with on.admin.begin() as c:
        c.execute(text("UPDATE pm_tasks SET completed_at = now() WHERE id = CAST(:t AS uuid)"),
                  {"t": done})
        c.execute(text("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"),
                  {"t": filed})
    for wanted, word in ((title, "No open task"), (done, "is closed"), (filed, "is archived")):
        said = await _chat(on, monkeypatch, _start(on, wanted))
        assert word in said and "Nothing was started" in said, said
    assert asked == []
    open_ = on.seeder.task(on.team, on.doing, f"{title} again")
    assert (await _chat(on, monkeypatch, _start(on, title))).startswith("Asked ")
    assert len(_runs_of(on, open_)) == 1 and _runs_of(on, done) == [] == _runs_of(on, filed)


async def test_r8_a_hit_in_a_description_only_gives_a_question(on, monkeypatch) -> None:
    """D5."""
    asked = approve(monkeypatch)
    task = on.seeder.task(on.team, on.doing, "W4 plan of the week")
    with on.admin.begin() as c:
        c.execute(text("UPDATE pm_tasks SET description = 'Look at the zircon valve first.'"
                       " WHERE id = CAST(:t AS uuid)"), {"t": task})
    said = await _chat(on, monkeypatch, _start(on, "zircon valve"))
    assert "Ask the member" in said and "«W4 plan of the week»" in said, said
    assert asked == [] and _runs_of(on, task) == []


@pytest.mark.parametrize("change", [
    "title = 'W4 another thing'", "archived_at = now()", "completed_at = now()"])
async def test_r8_a_task_that_changed_while_the_card_was_open_gets_no_start(
        on, monkeypatch, change) -> None:
    """D6."""
    from acb_skills import ask_tools

    task = on.seeder.task(on.team, on.doing, "W4 press")

    async def press(**_kw: Any) -> bool:
        with on.admin.begin() as c:
            c.execute(text(f"UPDATE pm_tasks SET {change} WHERE id = CAST(:t AS uuid)"),
                      {"t": task})
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", press)
    said = await _chat(on, monkeypatch, _start(on, task))
    assert "while the card was open" in said, said
    assert _runs_of(on, task) == []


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


@pytest.fixture
def boxes(on):
    """Three machines of the member: one that is on, one that is off, and one that
    never called. They go at the end, so each other test sees one editor only."""
    ids: dict[str, str] = {}
    with on.admin.begin() as c:
        for name, seen in (("w4-on", "now()"), ("w4-off", "now() - interval '2 days'"),
                           ("w4-never", "NULL")):
            ids[name] = str(c.execute(text(
                "INSERT INTO agent_connection (organization_id, member_email, client_id,"
                " client_name, client_origin, scopes, include_personal, expires_at,"
                " credential, last_used_at) VALUES (CAST(:o AS uuid), :m, :client, :name,"
                " :origin, CAST(:s AS text[]), true, now() + interval '1 day', 'box',"
                f" {seen}) RETURNING id"),
                {"o": on.org, "m": MEMBER, "client": agent_oauth.BOX_CLIENT_ID, "name": name,
                 "origin": w.ORIGIN, "s": list(w.WRITE_SCOPES)}).scalar())
    yield ids
    with on.admin.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs WHERE connection_id = ANY(CAST(:i AS uuid[]))"),
                  {"i": list(ids.values())})
        c.execute(text("DELETE FROM agent_connection WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": list(ids.values())})


async def test_r8_the_place_of_the_real_route_picks_the_machine(on, boxes, monkeypatch) -> None:
    """D7. ``GET /agent-access/connections`` on a real database says which machine
    starts an agent now. The member names none, and the one that is on gets it. A
    machine that is off and one that the route does not offer get nothing."""
    from acb_skills.integrations_admin_tools import my_agent_connections
    from skill_projects import agent_places, start_agent

    asked = approve(monkeypatch)
    # The route itself. Each row has a place, and the server decides the offer.
    rows, why = await _chat(on, monkeypatch, my_agent_connections)
    assert why == ""
    place = {r["id"]: r["place"] for r in rows}
    assert place[boxes["w4-on"]]["starts"] == "now" and place[boxes["w4-on"]]["offer"] is True
    assert place[boxes["w4-off"]]["starts"] == "offline" and place[boxes["w4-off"]]["offer"] is True
    assert place[boxes["w4-never"]]["offer"] is False
    assert place[on.c["write"]]["offer"] is False, "an editor with no machine beside a box"

    said = await _chat(on, monkeypatch, agent_places)
    assert said.index(boxes["w4-on"]) < said.index(boxes["w4-off"]), "the order of the server"
    assert boxes["w4-never"] not in said and on.c["write"] not in said, said

    task = on.seeder.task(on.team, on.doing, "W4 place")
    for wanted, word in (("w4-off", "is off"), (boxes["w4-off"], "is off"),
                         ("w4-never", "No connected machine"),
                         (on.c["write"], "No connected machine")):
        got = await _chat(on, monkeypatch, lambda p=wanted: start_agent("Go", task=task, place=p))
        assert word in got, got
    assert asked == [] and _runs_of(on, task) == []

    said = await _chat(on, monkeypatch, lambda: start_agent("Go", task=task))
    assert said.startswith("Asked «w4-on» ") and "Starts right away" in said, said
    assert "machine: «w4-on» («Starts right away»)" in asked[0]["context"].split("\n")
    (run,) = _runs_of(on, task)
    assert str(run.connection_id) == boxes["w4-on"]


async def test_r8_the_sessions_are_the_open_ones_and_those_of_one_day(on, monkeypatch) -> None:
    """D1, D2 and D8."""
    from skill_projects import agent_sessions
    from skill_projects.client import get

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
    # The name that the server makes of the task, and then the label of the agent.
    page = await _chat(on, monkeypatch, lambda: get(
        "/projects/agent-runs", {"sessions": "true", "with_task": "true"}))
    named = {r["id"]: (r["name"], r["task"]) for r in page["rows"]}
    name, task = named[ids["open"]]
    assert name == f"#{task['number']} W4 session open" and f"- «{name}» · " in said
    with on.admin.begin() as c:
        c.execute(text("UPDATE pm_agent_runs SET agent_label = 'backend-3'"
                       " WHERE id = CAST(:r AS uuid)"), {"r": ids["open"]})
    assert "- «backend-3» · " in await _chat(on, monkeypatch, agent_sessions)
    # No other read gets the key, so it never reaches an agent outside Metorite.
    plain = await _chat(on, monkeypatch, lambda: get(
        "/projects/agent-runs", {"with_task": "true"}))
    assert plain["rows"] and not [r for r in plain["rows"] if "name" in r]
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


# ── The ready places (READY-1d, §21.8) ──────────────────────────────────────


def _cli(**over: Any) -> dict[str, Any]:
    return {"agent": "custom:zz-9", "signed_in": "yes", "takes_tasks": True, **over}


#: The report of a machine, by the code that the route then gives.
REPORTS: dict[str, dict[str, Any]] = {
    "offline": {"ago": "2 days"},
    "foreman_old": {"agents": [{"agent": "claude", "signed_in": "yes"}]},
    "no_folder": {"folders": []},
    "agent_missing": {"agents": []},
    "signed_out": {"agents": [_cli(signed_in="no")]},
    "account": {"agents": [_cli(blocked="account")]},
    "room": {"agents": [_cli(blocked="room")]},
}


@pytest.fixture
def seats(on, monkeypatch):
    """Two machines of the member that can start agents, with the rule of a ready
    place on. ``w4-good`` is ready. A test gives ``w4-left`` its report."""
    monkeypatch.setattr(get_settings(), "forge_orgs", "*")
    monkeypatch.setattr(get_settings(), "forge_ready_orgs", "*")
    ids: dict[str, str] = {}
    with on.admin.begin() as c:
        for name in ("w4-good", "w4-left"):
            ids[name] = str(c.execute(text(
                "INSERT INTO agent_connection (organization_id, member_email, client_id,"
                " client_name, client_origin, scopes, include_personal, expires_at,"
                " credential, last_used_at) VALUES (CAST(:o AS uuid), :m, :client, :name,"
                " :origin, CAST(:s AS text[]), false, now() + interval '1 day', 'box',"
                " now()) RETURNING id"),
                {"o": on.org, "m": MEMBER, "client": agent_oauth.BOX_CLIENT_ID, "name": name,
                 "origin": w.ORIGIN, "s": [agent_oauth.BOX_RUNNER]}).scalar())

    def report(name: str, *, ago: str = "5 seconds", agents: Any = None,
               folders: Any = None) -> None:
        clis = [_cli()] if agents is None else agents
        where = [{"label": "x", "project_id": on.team}] if folders is None else folders
        with on.admin.begin() as c:
            c.execute(text(
                "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
                " foreman_seen_at, agents, folders) VALUES (CAST(:o AS uuid), CAST(:c AS uuid),"
                " :m, now() - CAST(:ago AS interval), CAST(:a AS jsonb), CAST(:f AS jsonb))"
                " ON CONFLICT (organization_id, connection_id) DO UPDATE SET"
                " foreman_seen_at = EXCLUDED.foreman_seen_at, agents = EXCLUDED.agents,"
                " folders = EXCLUDED.folders"),
                {"o": on.org, "c": ids[name], "m": MEMBER, "ago": ago,
                 "a": json.dumps(clis), "f": json.dumps(where)})

    report("w4-good")
    yield SimpleNamespace(good=ids["w4-good"], left=ids["w4-left"], report=report)
    with on.admin.begin() as c:
        # Each table that names a connection, the child rows first.
        for table, key in (("pm_agent_runs", "connection_id"), ("agent_box_health", "connection_id"),
                           ("agent_connection", "id")):
            c.execute(text(f"DELETE FROM {table} WHERE {key} = ANY(CAST(:i AS uuid[]))"),
                      {"i": list(ids.values())})


async def _place(on, monkeypatch, cid: str, **work: str) -> dict[str, Any]:
    """``place`` of the real route for one connection."""
    from acb_skills.integrations_admin_tools import my_agent_connections

    rows, why = await _chat(on, monkeypatch, lambda: my_agent_connections(**work))
    assert why == "", why
    return next(r["place"] for r in rows if r["id"] == cid)


@pytest.mark.parametrize("code", list(REPORTS))
async def test_r8_the_chat_says_the_sentence_of_the_route(on, seats, monkeypatch, code) -> None:
    """Y12, D9 and D10. The picker prints ``left`` of this route. The chat says the
    same words for the same facts, and no row is written."""
    from skill_projects import agent_places, start_agent

    asked = approve(monkeypatch)
    seats.report("w4-left", **REPORTS[code])
    task = on.seeder.task(on.team, on.doing, "W4 ready words")
    left = (await _place(on, monkeypatch, seats.left, task_id=task))["left"]
    assert left["code"] == code and left["text"] and left["step"]
    words = f"«{left['text']} {left['step']}»"
    for wanted in ("w4-left", seats.left):
        said = await _chat(on, monkeypatch, lambda p=wanted: start_agent("Go", task=task, place=p))
        assert said == (f"«w4-left» is not ready, so nothing was started: {words} Ready now: "
                        "«w4-good». Ask the member if one of these is right.")
    if code != "no_folder":  # the list with no task tests no folder (§21.6)
        said = await _chat(on, monkeypatch, agent_places)
        assert words in said and seats.good in said and seats.left not in said, said
        assert "Client" not in said, "an editor sign-in is no place"
    # With no ready machine, the chat says why for the task and for a new task.
    seats.report("w4-good", folders=[])
    for kw in ({"task": task}, {"new_task_title": "W4 not ready", "project": on.team}):
        said = await _chat(on, monkeypatch, lambda k=kw: start_agent("Go", **k))
        assert said.startswith("No machine can take this now") and words in said, said
        assert "w4-good has no folder for this project." in said
    assert asked == [] and _runs_of(on, task) == []
    assert _rows(on, "SELECT 1 FROM pm_tasks WHERE title = 'W4 not ready'") == []


async def test_r8_a_ready_machine_gets_the_start(on, seats, monkeypatch) -> None:
    """For a task, and for a new one. The route takes the press of each."""
    from skill_projects import start_agent

    seats.report("w4-left", **REPORTS["room"])
    approve(monkeypatch)
    task = on.seeder.task(on.team, on.doing, "W4 ready start")
    said = await _chat(on, monkeypatch, lambda: start_agent("Go", task=task))
    assert said.startswith("Asked «w4-good» ") and "Starts right away" in said, said
    said = await _chat(on, monkeypatch, lambda: start_agent(
        "Go", new_task_title="W4 ready new", project=on.team))
    assert said.startswith("Asked «w4-good» "), said
    (made,) = _rows(on, "SELECT id FROM pm_tasks WHERE title = 'W4 ready new'")
    for tid in (task, str(made.id)):
        (run,) = _runs_of(on, tid)
        assert str(run.connection_id) == seats.good
        assert len(_rows(on, "SELECT 1 FROM pm_agent_run_starts WHERE run_id = :r",
                         r=run.id)) == 1


@pytest.mark.parametrize("new", [False, True])
async def test_r8_a_machine_that_filled_up_while_the_card_was_open_gets_nothing(
        on, seats, monkeypatch, new) -> None:
    """D11. No run, and no task."""
    from acb_skills import ask_tools
    from skill_projects import start_agent

    task = on.seeder.task(on.team, on.doing, "W4 filled up")

    async def press(**_kw: Any) -> bool:
        seats.report("w4-good", **REPORTS["room"])
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", press)
    kw = {"new_task_title": "W4 filled new", "project": on.team} if new else {"task": task}
    said = await _chat(on, monkeypatch, lambda: start_agent("Go", place="w4-good", **kw))
    left = (await _place(on, monkeypatch, seats.good, task_id=task))["left"]
    assert said == ("«w4-good» is not ready now, so nothing was started: "
                    f"«{left['text']} {left['step']}»")
    assert _runs_of(on, task) == []
    assert _rows(on, "SELECT 1 FROM pm_tasks WHERE title = 'W4 filled new'") == []


async def test_r8_the_refusal_of_the_press_has_the_words_of_the_list(
        on, seats, monkeypatch) -> None:
    """D12. The machine fills up after the last read of the tool. The real route
    refuses with 409, and the chat says its sentence and its step."""
    from skill_projects import agent_starts, start_agent

    approve(monkeypatch)
    seats.report("w4-left")
    task = on.seeder.task(on.team, on.doing, "W4 late")
    real = agent_starts._post_start

    async def late(*args: Any) -> Any:
        seats.report("w4-good", **REPORTS["account"])
        return await real(*args)

    monkeypatch.setattr(agent_starts, "_post_start", late)
    said = await _chat(on, monkeypatch, lambda: start_agent("Go", task=task, place="w4-good"))
    left = (await _place(on, monkeypatch, seats.good, task_id=task))["left"]
    assert said == (f"Refused: «{left['text']} {left['step']}» Ready now: «w4-left». Ask the "
                    "member if one of these is right. Nothing was started.")
    assert _runs_of(on, task) == []


async def test_r8_with_the_rule_off_the_work_of_a_start_changes_nothing(
        on, seats, monkeypatch) -> None:
    """§21.9. Off, the route reads no key, and the chat offers what it did before."""
    from acb_skills.integrations_admin_tools import my_agent_connections
    from skill_projects import agent_places, start_agent

    monkeypatch.setattr(get_settings(), "forge_ready_orgs", "")
    seats.report("w4-left", **REPORTS["room"])
    task = on.seeder.task(on.team, on.doing, "W4 rule off")
    answers = [await _chat(on, monkeypatch, lambda k=kw: my_agent_connections(**k)) for kw in (
        {}, {"task_id": task}, {"project_id": on.team}, {"task_id": str(uuid.uuid4())})]
    assert all(a == answers[0] for a in answers) and answers[0][1] == ""
    assert not [r for r in answers[0][0] if {"ready", "left"} & set(r["place"])]
    said = await _chat(on, monkeypatch, agent_places)
    assert seats.left in said and "not ready" not in said, said
    approve(monkeypatch)
    said = await _chat(on, monkeypatch, lambda: start_agent("Go", task=task, place="w4-left"))
    assert said.startswith("Asked «w4-left» "), said
