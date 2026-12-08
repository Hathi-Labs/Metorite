"""Task 5284 — "Send to me": a person takes a question that names nobody (R8).

Spec: ``project-docs/specs/waiting_on_me.md`` (AP-16, the "Send to me"
paragraph) and ``external_agent_access.md`` §12.8. The owner's answers on task
5284: 9be4c03b (a person activity of the new kind ``addressed``) and d645ffb5
(migration 640 widens the CHECK of ``pm_agent_run_activities.type``).

The rule. ``POST /projects/agent-runs/{run}/questions/{question}/take`` writes
one ``addressed`` row with ``for`` = the session member. The question row does
not change. ``filters.addressee_sql`` reads the newest ``addressed`` row over
the ``for`` of the question, so For me, ``asked_you`` and the answer rule move
together. The circle check is ``agent_runs.ask_for_of``, reused.

Run on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_question_send_to_me_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py`` and ``F`` is
``gateway/routes/projects/filters.py``.

* M1. ``G`` ``_write_take``: drop the call of ``ask_for_of``.
  ``test_a_viewer_outside_the_circle_is_refused``.
* M2. ``G`` ``_write_take``: drop the ``addressee_of`` refusal.
  ``test_a_named_question_is_refused`` and ``test_a_taken_question_is_refused``.
* M3. ``G`` ``_write_take``: drop the open test.
  ``test_an_answered_question_is_refused``.
* M4. ``F`` ``addressee_sql``: read only the ``for`` of the question.
  ``test_send_to_me_puts_the_question_in_for_me``.
* M5. ``G`` ``take_key``: a key that changes on each call.
  ``test_a_repeat_writes_one_row``.
* M6. Migration 640 removed. ``test_the_check_takes_addressed``.
* M7. ``G`` ``_stamp_answer``: select ``a.*``, not ``question_cols``.
  ``test_the_answer_of_the_taker_is_stamped_as_the_addressee``.
* M8. ``gateway/routes/projects/analytics_waiting.py`` ``_questions``: read
  the raw ``for``. ``test_the_waiting_report_names_the_taker``.
* M9. ``G`` ``_write_take``: let the named person take their own question.
  ``test_the_named_decider_cannot_take_their_own_question``.
* M10. ``G`` ``ask_for_of``: drop the active member test, and let
  ``_member_who_sees`` pass every address. ``test_a_member_who_left_is_refused``.
  Each check alone refuses a suspended member, so one mutation alone stays
  green.
* M11. ``G`` ``take_agent_question``: emit ``pm.task.comment_added``.
  ``test_a_take_emits_no_comment_event``.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from gateway.routes.projects import agent_runs
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit import _agent_board_r8 as b
from tests.unit.test_agent_ask_for_r8 import _role
from tests.unit.test_agent_runs_r8 import (
    _act,
    _principal,
    _seed_connection,
    _select,
    _session,
    _start,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"

MEMBER = "t5284-member@take.test"
CREATOR = "t5284-creator@take.test"
ASSIGNEE = "t5284-assignee@take.test"
#: Watches the task, so the circle holds them. Not in the answer set.
WATCHER = "t5284-watcher@take.test"
#: Holds the role admin. Not in the circle.
ADMIN = "t5284-admin@take.test"
#: Sees the task through the org grant. In no set, and no role.
VIEWER = "t5284-viewer@take.test"
#: A member of the other organization.
OUTSIDER = "t5284-outsider@take.test"

EVERYONE = (MEMBER, CREATOR, ASSIGNEE, WATCHER, ADMIN, VIEWER)


def _person(email: str, org: str, *, roles: tuple[str, ...] = ()) -> UserContext:
    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:projects"], roles=roles), organization_id=org,
    )


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    org = promoted.org_a
    ns = SimpleNamespace(p=promoted, org=org)
    for who in EVERYONE:
        b.member(promoted, org, who)
    b.member(promoted, promoted.org_b, OUTSIDER)
    _role(promoted, org, ADMIN, "admin")
    ns.proj = b.project(promoted, org, CREATOR, grant="org")
    ns.task = b.task(promoted, org, CREATOR, ns.proj, assignee=ASSIGNEE,
                     title="Send to me")
    ns.conn = _seed_connection(promoted, org, MEMBER)
    ns.agent = _principal(MEMBER, org, agent_connection=ns.conn)
    ns.people = {who: _person(who, org, roles=("admin",) if who == ADMIN else ())
                 for who in EVERYONE}
    ns.outsider = _person(OUTSIDER, promoted.org_b, roles=("admin",))
    return ns


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_questions_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
        c.execute(text("DELETE FROM pm_notifications"))
        c.execute(text("DELETE FROM pm_activities WHERE type = 'comment'"))
        c.execute(text("DELETE FROM pm_task_watchers"))
        c.execute(text(
            "INSERT INTO pm_task_watchers (organization_id, task_id, watcher) "
            "VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :w)"),
            {"o": world.org, "t": world.task, "w": WATCHER})
    return world


async def _ask(w: Any, call: Any, named: str | None = None) -> tuple[str, str]:
    """An open question on a new run. Returns ``(run id, question id)``."""
    run = await _start(w, call, user=w.agent, task=w.task)
    body = _select("Merge it?")
    if named is not None:
        body["for"] = named
    asked = await _act(call, w.agent, run["id"], **body)
    assert asked.status_code == 201, asked.text
    return run["id"], asked.json()["activity"]["id"]


async def _take(call: Any, user: Any, run: str, question: str, body: dict | None = None) -> Any:
    return await call(user, "POST",
                      f"/projects/agent-runs/{run}/questions/{question}/take", body)


def _addressed(w: Any) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT actor, actor_via, content, in_reply_to, organization_id"
            "  FROM pm_agent_run_activities WHERE type = 'addressed' ORDER BY seq")))


def _run_row(w: Any, run: str) -> Any:
    with w.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT status, last_activity_at, last_agent_activity_at FROM pm_agent_runs"
            " WHERE id = CAST(:r AS uuid)"), {"r": run}).one()


async def _for_me(call: Any, w: Any) -> dict[str, str | None]:
    """Each actor whose For me lists the open question, with its ``why``."""
    listed: dict[str, str | None] = {}
    for who, person in w.people.items():
        got = await call(person, "GET", "/projects/agent-questions?scope=mine")
        assert got.status_code == 200, got.text
        for row in got.json()["rows"]:
            listed[who] = row["why"]
    return listed


def _migration() -> Path:
    """The migration of the kind, found by CONTENT and never by number (R1)."""
    hits = [p for p in MIGRATIONS.glob("*.sql")
            if re.match(r"\d+_", p.name)
            and "pm_agent_run_activities_type_check" in p.read_text(encoding="utf-8")
            and "'addressed'" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0]


class TestTheMigrationText:

    def test_the_migration_is_expand_only(self) -> None:
        """The new CHECK holds the six old kinds and ``addressed``, so old
        code keeps writing. It is added NOT VALID and then validated."""
        sql = _migration().read_text(encoding="utf-8")
        listed = re.search(r"CHECK \(type = ANY \(ARRAY\[(.*?)\]\)\)", sql, re.S)
        assert listed is not None
        kinds = set(re.findall(r"'([a-z_]+)'", listed.group(1)))
        assert kinds == set(agent_runs.ACTIVITY_TYPES)
        assert {"prompt", "thought", "action", "response", "elicitation", "error"} < kinds
        assert "NOT VALID" in sql and "VALIDATE CONSTRAINT" in sql


@_DB_GATE
class TestTheCheck:

    async def test_the_check_takes_addressed(self, w):
        """M6. The real database takes an ``addressed`` row and still refuses
        a kind that is not in the list."""
        async with _session(w.p) as call:
            run, _ = await _ask(w, call)
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, type,"
                " actor) VALUES (CAST(:o AS uuid), CAST(:r AS uuid), CAST(:t AS uuid), 'addressed', :m)"),
                {"o": w.org, "r": run, "t": w.task, "m": ADMIN})
        with pytest.raises(IntegrityError), w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, type,"
                " actor) VALUES (CAST(:o AS uuid), CAST(:r AS uuid), CAST(:t AS uuid), 'invalid', :m)"),
                {"o": w.org, "r": run, "t": w.task, "m": ADMIN})


@_DB_GATE
class TestSendToMe:

    async def test_send_to_me_puts_the_question_in_for_me(self, w):
        """M4. After the take, For me of the taker lists the question with the
        reason ``asked_you``. A viewer and the watcher who did not take it do
        not see it. The answer set of the task keeps its own reasons."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            before = await _for_me(call, w)
            got = await _take(call, w.people[ADMIN], run, question)
            after = await _for_me(call, w)
            everyone = await call(w.people[ADMIN], "GET", "/projects/agent-questions?scope=everyone")
        assert got.status_code == 201, got.text
        assert got.json()["created"] is True
        assert got.json()["activity"]["type"] == "addressed"
        assert ADMIN not in before
        assert after[ADMIN] == "asked_you"
        assert VIEWER not in after and WATCHER not in after
        assert {MEMBER, CREATOR, ASSIGNEE} <= set(after)
        (row,) = everyone.json()["rows"]
        assert row["addressee"]["is_you"] is True

    async def test_the_taker_may_answer(self, w):
        """The answer rule reads the same text: a watcher outside the answer
        set takes the question, and then answers it."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            refused = await _act(call, w.people[WATCHER], run, type="prompt", selected=["pg"])
            got = await _take(call, w.people[WATCHER], run, question)
            answered = await _act(call, w.people[WATCHER], run, type="prompt", selected=["pg"])
        assert refused.status_code == 403, refused.text
        assert got.status_code == 201, got.text
        assert answered.status_code == 201, answered.text

    async def test_a_repeat_writes_one_row(self, w):
        """M5. The same person twice: one row, and the repeat says 200."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            first = await _take(call, w.people[ADMIN], run, question)
            again = await _take(call, w.people[ADMIN], run, question)
        assert first.status_code == 201, first.text
        assert again.status_code == 200, again.text
        assert again.json()["created"] is False
        assert again.json()["activity"]["id"] == first.json()["activity"]["id"]
        assert len(_addressed(w)) == 1

    async def test_a_viewer_outside_the_circle_is_refused(self, w):
        """M1. A person who can open the task, outside the circle and with no
        role owner, admin or manager, gets 403 and nothing is written."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            got = await _take(call, w.people[VIEWER], run, question)
        assert got.status_code == 403, got.text
        assert got.json()["detail"]["error"] == agent_runs.TAKE_REFUSED
        assert _addressed(w) == []

    async def test_an_answered_question_is_refused(self, w):
        """M3. An answered question is not open: 409, and nothing written."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            answered = await _act(call, w.people[MEMBER], run, type="prompt", selected=["pg"])
            got = await _take(call, w.people[ADMIN], run, question)
        assert answered.status_code == 201, answered.text
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == agent_runs.TAKE_NOT_OPEN
        assert _addressed(w) == []

    async def test_a_closed_run_is_refused(self, w):
        """A run that ended holds no open question."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET status = 'completed'"
                               " WHERE id = CAST(:r AS uuid)"), {"r": run})
            got = await _take(call, w.people[ADMIN], run, question)
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == agent_runs.TAKE_NOT_OPEN
        assert _addressed(w) == []

    async def test_a_named_question_is_refused(self, w):
        """M2. A question that names a decider is not free to take."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call, named=ASSIGNEE)
            got = await _take(call, w.people[ADMIN], run, question)
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == agent_runs.TAKE_HAS_DECIDER
        assert _addressed(w) == []

    async def test_a_taken_question_is_refused(self, w):
        """M2. A second person cannot take a question that a person took."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            first = await _take(call, w.people[ADMIN], run, question)
            second = await _take(call, w.people[WATCHER], run, question)
        assert first.status_code == 201, first.text
        assert second.status_code == 409, second.text
        assert second.json()["detail"]["error"] == agent_runs.TAKE_HAS_DECIDER
        assert len(_addressed(w)) == 1

    async def test_a_member_of_another_org_cannot_write(self, w):
        """R5. A member of the other org, with the role admin there, gets 404
        and writes nothing."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            got = await _take(call, w.outsider, run, question)
        assert got.status_code == 404, got.text
        assert _addressed(w) == []

    async def test_the_run_does_not_move(self, w):
        """The take is not an event of the run: the status and both clocks
        stay as they were."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            before = _run_row(w, run)
            got = await _take(call, w.people[ADMIN], run, question)
        assert got.status_code == 201, got.text
        assert got.json()["run"]["status"] == "awaiting"
        assert _run_row(w, run) == before

    async def test_the_person_comes_from_the_session(self, w):
        """R5. A body that names another person changes nothing: the row
        holds the session member, in lower case, with no client stamp and no
        ``in_reply_to``, so the question stays open for every read."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            got = await _take(call, w.people[ADMIN], run, question,
                              {"for": VIEWER, "actor": VIEWER})
        assert got.status_code == 201, got.text
        (row,) = _addressed(w)
        assert row.actor == ADMIN and row.actor_via is None and row.in_reply_to is None
        assert row.content["for"] == ADMIN and row.content["question"] == question
        assert str(row.organization_id) == w.org

    async def test_an_agent_is_refused(self, w):
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            got = await _take(call, w.agent, run, question)
        assert got.status_code == 403, got.text
        assert _addressed(w) == []

    async def test_with_the_flag_off_the_route_is_404(self, w, monkeypatch):
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
            got = await _take(call, w.people[ADMIN], run, question)
        assert got.status_code == 404, got.text
        assert _addressed(w) == []

    async def test_the_timeline_line_sends_no_bell(self, w):
        """The take writes one timeline comment, "<name> took this question",
        and no bell."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            with w.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM pm_notifications"))
            got = await _take(call, w.people[ADMIN], run, question)
        assert got.status_code == 201, got.text
        with w.p.admin_engine.connect() as c:
            bells = c.execute(text("SELECT count(*) FROM pm_notifications")).scalar()
            line = c.execute(text(
                "SELECT body FROM pm_activities WHERE type = 'comment'"
                " AND meta ->> 'agent_kind' = 'addressed'")).scalar()
        assert bells == 0
        assert line == agent_runs.TAKEN_BODY.format(name=ADMIN)


@_DB_GATE
class TestTheFencesOfATake:
    """Fix round 1 (R7). Each read of "the person a question is for" that a
    take changes holds a test here, so a read of the raw ``for`` goes red."""

    async def test_the_answer_of_the_taker_is_stamped_as_the_addressee(self, w, monkeypatch):
        """M7. ``_stamp_answer`` reads ``question_cols``. With the flag on, the
        watcher takes the question and answers it: ``answered_as`` is
        ``addressee`` and ``rule_bound`` is true. A read of the raw ``for``
        stamps no right and no bind."""
        monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", "*")
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            took = await _take(call, w.people[WATCHER], run, question)
            answered = await _act(call, w.people[WATCHER], run, type="prompt", selected=["pg"])
        assert took.status_code == 201, took.text
        assert answered.status_code == 201, answered.text
        with w.p.admin_engine.connect() as c:
            stamp = c.execute(text(
                "SELECT content FROM pm_agent_run_activities"
                " WHERE in_reply_to = CAST(:q AS uuid) AND type = 'prompt'"),
                {"q": question}).scalar()
        assert stamp["answered_as"] == "addressee"
        assert stamp["rule_bound"] is True

    async def test_the_waiting_report_names_the_taker(self, w, monkeypatch):
        """M8. ``analytics_waiting._questions`` reads ``addressee_of``. With the
        flag on, the row of the question names the person who took it."""
        monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", "*")
        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            took = await _take(call, w.people[ADMIN], run, question)
            got = await call(w.people[ADMIN], "POST", "/projects/reports/preview", {
                "project_id": w.proj["id"],
                "config": {"sections": ["waiting"], "weeks": 12, "skip_current_week": False}})
        assert took.status_code == 201, took.text
        assert got.status_code == 200, got.text
        (row,) = got.json()["sections"]["waiting"]["questions"]
        assert row["run_id"] == run
        assert row["person"] == ADMIN

    async def test_the_named_decider_cannot_take_their_own_question(self, w):
        """M9. The question names the assignee. The assignee's own take is a
        409 too, and its text says "you". Nothing is written."""
        async with _session(w.p) as call:
            run, question = await _ask(w, call, named=ASSIGNEE)
            got = await _take(call, w.people[ASSIGNEE], run, question)
        assert got.status_code == 409, got.text
        assert got.json()["detail"]["error"] == agent_runs.TAKE_HAS_DECIDER
        assert got.json()["detail"]["message"] == agent_runs.TAKE_HAS_DECIDER_TEXT.format(
            named="you")
        assert _addressed(w) == []

    async def test_a_member_who_left_is_refused(self, w):
        """M10. ``ask_for_of`` takes only an active member. The watcher is in
        the circle, but their status is ``suspended``. An agent cannot name
        them (422), and their own take finds no run (404). Nothing is
        written."""
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_user SET status = 'suspended' WHERE lower(email) = :e"),
                      {"e": WATCHER})
        try:
            async with _session(w.p) as call:
                run = await _start(w, call, user=w.agent, task=w.task)
                named = await _act(call, w.agent, run["id"], **_select("Merge it?"),
                                   **{"for": WATCHER})
                asked = await _act(call, w.agent, run["id"], **_select("Merge it?"))
                question = asked.json()["activity"]["id"]
                got = await _take(call, w.people[WATCHER], run["id"], question)
        finally:
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE app_user SET status = 'active' WHERE lower(email) = :e"),
                          {"e": WATCHER})
        assert named.status_code == 422, named.text
        assert named.json()["detail"]["error"] == agent_runs.ASK_FOR_REFUSED
        assert got.status_code == 404, got.text
        assert _addressed(w) == []

    async def test_a_take_emits_no_comment_event(self, w, monkeypatch):
        """M11. The take line is not a comment to people, so it fires no
        ``pm.task.comment_added`` (as Resume)."""
        sent: list[str] = []

        async def _spy(name: str, *_a: Any, **_k: Any) -> None:
            sent.append(name)

        async with _session(w.p) as call:
            run, question = await _ask(w, call)
            monkeypatch.setattr(agent_runs, "emit", _spy)
            got = await _take(call, w.people[ADMIN], run, question)
        assert got.status_code == 201, got.text
        assert "pm.task.comment_added" not in sent
