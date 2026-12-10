"""SW-18c: the reviewer decides agent work from the chat, on the real gateway (R8).

Spec: ``project-docs/specs/agent_coordination.md`` SW-18c.

The real gateway app, the real MCP edge and the real chat tool, on a promoted
catalog of its own, as a NON-privileged NOBYPASSRLS role. An outside agent of
MEMBER sets a task to done over the edge. The policy store says that the
project needs review, so the done waits for REVIEWER. REVIEWER then decides in
the chat: the tool ``approve_agent_work`` through the skill's own client.

What a fake cannot prove, and this file does:

* the chat reads the wait from the real task read (G1), shows one card, and
  the real route approves or sends the work back;
* two sessions of the reviewer race, one approves and one requests changes:
  the route lets one through, and the other gets 409, by order of the reads;
* through the chat, the loser of the race says one sentence and writes nothing;
* a signed agent gets 403 on the route, so an agent never decides;
* the tool under ``no_person_present`` writes nothing.

Run (a private ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_review_chat_r8.py -v -rs

**The mutations (R7).** Each one turned the named test red. Commit first.

* D1. ``agent_review.py`` ``_CLAIM_SQL``: drop ``agent_review_requested_at =
  :seen``, AND ``decide_agent_review``: drop the ``seen is None`` 409. Then a
  second decision passes. ``test_r8_two_sessions_race_and_one_decision_wins``.
* D2. ``guarded.py`` ``approve_agent_work``: drop the ``no_person_present()``
  check. ``test_r8_the_tool_with_no_person_present_writes_nothing``.
"""

from __future__ import annotations

import asyncio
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

from acb_common import get_settings
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w
from tests.unit._projects_agent_fakes import approve

pytestmark = w._DB_GATE

MEMBER = w.MEMBER
REVIEWER = "reviewer@sw18chat.test"
ADMIN = "admin@sw18chat.test"
APPROVE = "/projects/tasks/{task_id}/agent-review"
_APP_ROLE = "acb_app_sw18chat"
_APP_PW = "sw18chat_scratch_pw"


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog: the agent's member, a reviewer, an admin,
    one project with a review lane, and one agent connection."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_sw18chat"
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
                       "VALUES (:id, 'sw18chat', 'sw18chat')"), {"id": org})
    a = w._Seeder(eng, org)
    a.number = 180_000
    a.member(MEMBER, ["feature:projects"])
    a.member(REVIEWER, ["feature:projects"])
    a.member(ADMIN, ["feature:projects", "admin:settings:manage"])
    team = a.project("Team", in_space=True)
    space = a.root(team)
    for who in (REVIEWER, ADMIN):
        a.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
              " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
              " RETURNING project_id", p=space, s=who, a=w.OWNER, o=org)
    world_ = SimpleNamespace(
        admin=eng, org=org, seeder=a, team=team,
        doing=a.status(team, "Doing", "in_progress", 1),
        review=a.status(team, "In review", "in_progress", 2),
        done=a.status(team, "Done", "done", 3),
        c={}, tok={})
    a.status(team, "To do", "todo", 0)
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
async def on(live, monkeypatch):
    """The review flag on, the policy store on for this org only, and the
    project rows saved once through the real ``POST /agent-policies``."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_review_enabled", True)
    monkeypatch.setattr(settings, "agent_policy_orgs", live.org)
    if not getattr(live, "policies_saved", False):
        for key, value in (("review_required", True), ("review_reviewer", REVIEWER)):
            saved = await _person(live, ADMIN, "POST", "/agent-policies", {
                "key": key, "scope_kind": "project", "scope_id": live.team,
                "tier": "any", "value": value})
            assert saved.status_code == 201, saved.text
        live.policies_saved = True
    return live


# ── Helpers ─────────────────────────────────────────────────────────────────


async def _person(world, email: str, method: str, path: str,
                  body: dict[str, Any] | None = None) -> httpx.Response:
    """One person request to the gateway, through the internal bearer."""
    from gateway.main import app as gateway_app

    raw = json.dumps(body).encode() if body is not None else b""
    headers = {"Authorization": f"Bearer {tw.INTERNAL}", "X-User-Email": email}
    if body is not None:
        headers["Content-Type"] = "application/json"

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, headers=headers, content=raw)
    return await tw._in_scope(world, go)


def _chat_client(monkeypatch, email: str) -> None:
    """The skill's client, pointed at the real gateway app as *email*."""
    import skill_projects.client as client
    from gateway.main import app as gateway_app

    real = httpx.AsyncClient
    monkeypatch.setattr(client, "httpx", types.SimpleNamespace(
        AsyncClient=lambda **kw: real(transport=httpx.ASGITransport(app=gateway_app), **kw),
        TransportError=httpx.TransportError, Response=httpx.Response))
    monkeypatch.setattr(client, "gateway_url", lambda: "http://gateway.test")
    monkeypatch.setattr(client, "current_user_email", lambda: email)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", tw.INTERNAL)


async def _waiting(world, title: str) -> str:
    """A task that the agent set to done, so it waits for REVIEWER."""
    task = world.seeder.task(world.team, world.doing, title)
    result = await tw._mcp(world, "write", "set_task_status", {
        "task_id": task, "status_id": world.done,
        "expected_version": tw._row(world, task).updated_at.isoformat()})
    assert result["isError"] is False, result
    row = tw._row(world, task)
    assert str(row.status_id) == world.review and row.agent_reviewer == REVIEWER
    return task


def _decisions(world, task: str) -> list[str]:
    with world.admin.begin() as c:
        return [str(r.meta["agent_review"]) for r in c.execute(text(
            "SELECT meta FROM pm_activities WHERE task_id = CAST(:t AS uuid)"
            " AND type = 'system' AND meta ? 'agent_review' ORDER BY created_at, id"),
            {"t": task})]


# ── The acceptance ──────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_agent_review_chat_r8.py" in r8_lists.must_run()


async def test_r8_the_chat_approves_with_one_card(on, monkeypatch) -> None:
    """Done-when 1: the chat approves, with one card, and the task is done."""
    from skill_projects import guarded

    task = await _waiting(on, "SW18C chat approve")
    _chat_client(monkeypatch, REVIEWER)
    asked = approve(monkeypatch)
    said = await tw._in_scope(on, lambda: guarded.approve_agent_work(task, "approve"))
    assert len(asked) == 1, said
    assert "Approved" in said, said
    row = tw._row(on, task)
    assert str(row.status_id) == on.done and row.agent_review_requested_at is None
    assert _decisions(on, task) == ["review_requested", "approved"]


async def test_r8_the_chat_requests_changes_with_one_card(on, monkeypatch) -> None:
    from skill_projects import guarded

    task = await _waiting(on, "SW18C chat changes")
    _chat_client(monkeypatch, REVIEWER)
    asked = approve(monkeypatch)
    said = await tw._in_scope(on, lambda: guarded.approve_agent_work(
        task, "request_changes", comment="Add the unit tests"))
    assert len(asked) == 1 and "comment: «Add the unit tests»" in asked[0]["context"]
    assert "Sent the work" in said, said
    row = tw._row(on, task)
    assert str(row.status_id) == on.doing and row.agent_review_requested_at is None
    assert _decisions(on, task) == ["review_requested", "changes_requested"]


async def test_r8_a_member_who_may_not_decide_gets_no_card(on, monkeypatch) -> None:
    """G1: ``can_decide`` of the real task read stops the card. MEMBER is not
    the reviewer and leads nothing."""
    from skill_projects import guarded

    task = await _waiting(on, "SW18C not mine")
    _chat_client(monkeypatch, MEMBER)
    asked = approve(monkeypatch)
    said = await tw._in_scope(on, lambda: guarded.approve_agent_work(task, "approve"))
    assert asked == [] and guarded.REVIEW_REFUSED in said
    assert tw._row(on, task).agent_review_requested_at is not None


async def test_r8_two_sessions_race_and_one_decision_wins(on) -> None:
    """Two sessions of the reviewer at once: one approves, one requests
    changes. The conditional clear lets ONE through. The other gets 409 and
    writes nothing. Its answer depends on the order of the two reads, and both
    answers are legal (``agent_coordination.md`` SW-18b): ``not_waiting`` when
    the clear is what refuses it, ``task_closed`` when the approve closed the
    task before its first check. The two tests below fix each order."""
    task = await _waiting(on, "SW18C race")
    path = APPROVE.format(task_id=task)
    got = await asyncio.gather(
        _person(on, REVIEWER, "POST", path, {"decision": "approve"}),
        _person(on, REVIEWER, "POST", path,
                {"decision": "request_changes", "comment": "Add the tests"}))
    codes = sorted(r.status_code for r in got)
    assert codes == [200, 409], [r.text for r in got]
    [lost] = [r for r in got if r.status_code == 409]
    assert _lost_answer(lost) in {"not_waiting", "task_closed"}, lost.text
    decided = _decisions(on, task)
    assert decided[0] == "review_requested" and len(decided) == 2
    assert tw._row(on, task).agent_review_requested_at is None


def _lost_answer(r: httpx.Response) -> str:
    """The code of a 409: the plain string of approve, or ``error`` of the
    ``{error, message}`` detail of a request for changes."""
    detail = r.json()["detail"]
    return detail["error"] if isinstance(detail, dict) else detail


@pytest.mark.parametrize("first,second", [
    ({"decision": "approve"},
     {"decision": "request_changes", "comment": "Add the tests"}),
    ({"decision": "request_changes", "comment": "Add the tests"},
     {"decision": "approve"}),
], ids=["approve_then_changes", "changes_then_approve"])
async def test_r8_a_decision_after_a_decision_is_not_waiting(on, first, second) -> None:
    """Not at once, but one after the other, in either order: the first wins,
    and the second gets the plain 409 ``not_waiting`` and writes nothing.
    ``task_closed`` shows only when the two requests interleave (the second read
    the wait before the first committed), so the race test above accepts both."""
    task = await _waiting(on, "SW18C one after one")
    path = APPROVE.format(task_id=task)
    won = await _person(on, REVIEWER, "POST", path, first)
    assert won.status_code == 200, won.text
    lost = await _person(on, REVIEWER, "POST", path, second)
    assert lost.status_code == 409 and _lost_answer(lost) == "not_waiting", lost.text
    assert len(_decisions(on, task)) == 2
    assert tw._row(on, task).agent_review_requested_at is None


async def test_r8_the_loser_of_a_chat_race_says_one_sentence(on, monkeypatch) -> None:
    """Through the chat: two cards, both approved. One wins. The other reads
    a stale version (412) or no wait (409), and says so in one sentence."""
    from skill_projects import guarded

    task = await _waiting(on, "SW18C chat race")
    _chat_client(monkeypatch, REVIEWER)
    approve(monkeypatch)
    said = await asyncio.gather(
        tw._in_scope(on, lambda: guarded.approve_agent_work(task, "approve")),
        tw._in_scope(on, lambda: guarded.approve_agent_work(
            task, "request_changes", comment="Add the tests")))
    won = [s for s in said if "Approved" in s or "Sent the work" in s]
    lost = [s for s in said if s not in won]
    assert len(won) == 1 and len(lost) == 1, said
    assert ("no longer waits for review" in lost[0]
            or "The task changed after the card" in lost[0]), lost[0]
    assert len(_decisions(on, task)) == 2


async def test_r8_a_signed_agent_gets_403(on) -> None:
    """An agent never decides: the route refuses a signed request before any
    read, and the wait stays."""
    task = await _waiting(on, "SW18C signed")
    signed = await tw._send(on, "POST", APPROVE.format(task_id=task),
                            body={"decision": "approve"})
    assert signed.status_code in (401, 403), signed.text
    row = tw._row(on, task)
    assert str(row.status_id) == on.review and row.agent_review_requested_at is not None


async def test_r8_the_tool_with_no_person_present_writes_nothing(on, monkeypatch) -> None:
    from acb_common.no_person import NO_PERSON_TEXT, no_person_scope
    from skill_projects import guarded

    task = await _waiting(on, "SW18C no person")
    _chat_client(monkeypatch, REVIEWER)
    asked = approve(monkeypatch)
    before = tw._row(on, task)

    async def act() -> str:
        with no_person_scope():
            return await guarded.approve_agent_work(task, "approve")

    said = await tw._in_scope(on, act)
    assert NO_PERSON_TEXT in said and asked == []
    after = tw._row(on, task)
    assert (after.status_id, after.agent_review_requested_at, after.updated_at) == (
        before.status_id, before.agent_review_requested_at, before.updated_at)


async def test_r8_with_the_flag_off_the_tool_says_review_is_off(on, monkeypatch) -> None:
    """Done-when 3: the flag off, the task read has no wait, and the tool says
    so before any card."""
    from skill_projects import guarded

    task = await _waiting(on, "SW18C flag off")
    monkeypatch.setattr(get_settings(), "agent_review_enabled", False)
    _chat_client(monkeypatch, REVIEWER)
    asked = approve(monkeypatch)
    said = await tw._in_scope(on, lambda: guarded.approve_agent_work(task, "approve"))
    assert asked == [] and "review is not on" in said
    assert tw._row(on, task).agent_review_requested_at is not None
