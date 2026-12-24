"""AP-16: an agent names the person that its question is for (``for``).

Spec: ``project-docs/specs/waiting_on_me.md`` §4.5 (ladder step 0), V11 and
the AP-16 slice block. Decision: D239 of ``work_plan.md`` §3 (owner, task
4346, answer d44d9e1d): "Circle, plus the owner, admins and managers. The
named person may answer." It amends D-EA-14 of ``external_agent_access.md``.

Two halves. The hermetic tests need no database: the one text and its order.
The R8 tests run the real ``/projects`` router on the phase-4-promoted catalog
as the NON-privileged app role, so FORCE RLS holds. A run and its question come
from the real routes, through a signed agent.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_ask_for_r8.py -v -rs

**The mutations (R7).** Each one turns the named test red. ``R`` is
``routes/projects/agent_runs.py``.

* F1. ``R`` ``ask_for_of``: drop the role arm (``tests.ranked``).
  ``test_a_named_admin_outside_the_circle_sees_it_in_for_me``.
* F2. ``R`` ``ask_for_of``: drop the circle arm (``task_audience``).
  ``test_a_named_watcher_answers_and_the_run_gets_it``.
* F3. ``R`` ``_write_activity``: skip ``ask_for_of`` and store the raw input.
  ``test_a_member_outside_the_circle_with_no_role_gets_422``.
* F4. ``R`` ``answer_reason_sql``: drop the ``asked_you`` arm.
  ``test_a_named_watcher_answers_and_the_run_gets_it``.
* F5. ``R`` ``_comment``: no bell for the addressee.
  ``test_the_bell_reaches_the_named_person``.
* F6. ``R`` ``_comment``: the addressee bell reads no flag.
  ``test_with_the_flag_off_the_named_person_gets_no_bell``.
* F7. ``rollup.py`` ``_waits``: ``person`` drops ``asked``.
  ``test_epic_rollup_r8.py::test_a_waiting_run_shows_the_named_person``.

**SW-121f (task 5042, ``agent_coordination.md`` §5.13.8, Q24g choice (d)).**
A question may name a second person in ``also_for``, beside ``for``. It
amends D239.1. The mutations:

* F8. ``R`` ``also_for_of``: drop the test of the run's member.
  ``test_an_also_for_that_is_the_run_member_gets_422``.
* F9. ``R`` ``also_for_of``: skip :func:`ask_for_of` for the second person.
  ``test_an_also_for_that_fails_a_test_of_for_gets_422``.
* F10. ``R`` ``also_for_of``: drop the test of the person in ``for``.
  ``test_an_also_for_equal_to_for_gets_422``.
* F11. ``R`` ``question_reason_sql``: drop ``also_for=True``.
  ``test_also_for_is_stored_and_both_people_see_it_in_for_me``.
* F13. ``R`` ``_validate_fields``: drop the refusal of ``also_for`` with
  ``giver_only``. ``test_also_for_with_giver_only_gets_422``.
* F12. ``R`` ``person_may_answer_sql`` or ``_answer_right_of``: read
  ``also_for`` with the flag off.
  ``test_with_the_flag_off_also_for_gives_no_answer_right``.
"""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from gateway.routes.projects import agent_runs, filters
from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit.test_agent_runs_r8 import (
    _act,
    _key,
    _principal,
    _seed_connection,
    _select,
    _session,
    _start,
    _status,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

CREATOR = "ap16-creator@askfor.test"
MEMBER = "ap16-member@askfor.test"
#: A plain member who watches the task. In the circle, with no role.
WATCHER = "ap16-watcher@askfor.test"
#: A plain member who leads the project of the task. In the circle.
LEAD = "ap16-lead@askfor.test"
#: Holds the role admin and sees the task through the org grant. Not in the circle.
NAMED_ADMIN = "ap16-admin@askfor.test"
#: A plain member who sees the task. Not in the circle, and no role.
OUTSIDER = "ap16-outsider@askfor.test"
#: Holds the role admin, and no grant shows the hidden task to them.
BLIND_ADMIN = "ap16-blind-admin@askfor.test"
#: A member of the other organization, with the role admin there.
B_ADMIN = "ap16-b-admin@askfor.test"
#: SW-121f. A plain member with no role. A test makes them a watcher, so the
#: tests of ``for`` pass, and then names them in ``also_for``.
SECOND = "ap16-second@askfor.test"

ANSWER_REFUSED = (
    "Only {name}, the creator of the task, its assignees, or an owner, admin or "
    "manager can answer this question. Ask one of them, or open the task and add "
    "a comment."
)
ANSWER_REFUSED_FOR = (
    "Only {named}, whom the agent asked, {name}, the creator of the task, its "
    "assignees, or an owner, admin or manager can answer this question. Ask one "
    "of them, or open the task and add a comment."
)


def _person(email: str, org: str, *, roles: tuple[str, ...] = ()) -> UserContext:
    """A person from the session: the address, the roles and the org."""
    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:projects"], roles=roles), organization_id=org,
    )


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic: the one text
# ═══════════════════════════════════════════════════════════════════════════


class TestTheOneText:

    def test_asked_you_comes_first(self) -> None:
        reason = agent_runs.answer_reason_sql("r")
        assert agent_runs.asked_you_sql("r.id") in reason
        assert reason.index("'asked_you'") < reason.index("'created'") \
            < reason.index("'assigned'") < reason.index("'my_agent'")

    def test_the_answer_set_holds_the_named_person(self) -> None:
        assert agent_runs.asked_you_sql("r.id") in agent_runs.person_may_answer_sql("r")
        assert agent_runs.asked_you_sql("s.run_id", me=filters.AGENT_FOCUS_ME) in (
            agent_runs.person_may_answer_sql("s", me=filters.AGENT_FOCUS_ME, run_id="s.run_id"))

    def test_the_named_person_is_read_from_the_content_of_the_open_question(self) -> None:
        sql = agent_runs.asked_you_sql("r.id")
        assert "content ->> 'for'" in sql and "content_metadata" not in sql
        assert "ORDER BY fq.seq DESC LIMIT 1" in sql and "in_reply_to = fq.id" in sql

    def test_also_for_reads_only_in_why_of_for_me(self) -> None:
        """SW-121f. ``why`` reads the second person. The answer set, the bell
        (the same text) and the live answer do not, so the flag alone gives
        the right (``_answer_right_of``)."""
        key = f"content ->> '{filters.ALSO_FOR_KEY}'"
        assert key in agent_runs.question_reason_sql("r")
        assert key in agent_runs.asked_you_sql("r.id", also_for=True)
        assert key not in agent_runs.asked_you_sql("r.id")
        assert key not in agent_runs.answer_reason_sql("r")
        assert key not in agent_runs.person_may_answer_sql("r")
        assert key not in filters.answerer_sql("p", "r", "TRUE")
        assert key not in filters.live_answer_sql("true")
        source = inspect.getsource(agent_runs._answer_right_of)
        assert "addressee_only and also_for_named(question) == me" in source

    def test_the_route_takes_for_and_never_an_org(self) -> None:
        """R5. The org of the named person is the org of the session."""
        assert agent_runs.ActivityIn.model_fields["ask_for"].alias == "for"
        assert filters.BOUND_ORG_SQL in agent_runs._ASK_FOR_SQL
        assert ":org" not in agent_runs._ASK_FOR_SQL
        source = inspect.getsource(agent_runs.ask_for_of)
        assert "_member_who_sees(" in source and "task_audience(" in source


# ═══════════════════════════════════════════════════════════════════════════
# R8: the world
# ═══════════════════════════════════════════════════════════════════════════


def _role(p: Any, org: str, email: str, slug: str) -> None:
    """Give *email* the org role *slug*, as ``acb_auth`` reads ``roles``."""
    with p.admin_engine.begin() as c:
        role = c.execute(text(
            "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
            "VALUES (CAST(:o AS uuid), :s, :s, true, 10) "
            "ON CONFLICT (organization_id, slug) DO UPDATE SET slug = EXCLUDED.slug "
            "RETURNING id"), {"o": org, "s": slug}).scalar()
        c.execute(text(
            "INSERT INTO user_role (user_id, role_id, organization_id) "
            "SELECT id, :r, CAST(:o AS uuid) FROM app_user WHERE email = :e "
            "ON CONFLICT DO NOTHING"),
            {"r": role, "e": email, "o": org})


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    """One project with a grant to the org, led by :data:`LEAD`. One task on it,
    with no assignee. One hidden project that only the run's member sees."""
    org, org_b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, org=org, org_b=org_b)
    for who in (CREATOR, MEMBER, WATCHER, LEAD, NAMED_ADMIN, OUTSIDER, BLIND_ADMIN, SECOND):
        b.member(promoted, org, who)
    b.member(promoted, org_b, B_ADMIN)
    for who in (NAMED_ADMIN, BLIND_ADMIN):
        _role(promoted, org, who, "admin")
    _role(promoted, org_b, B_ADMIN, "admin")

    ns.proj = b.project(promoted, org, CREATOR, grant="org")
    with promoted.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)"),
                  {"l": LEAD, "p": ns.proj["id"]})
    ns.task = b.task(promoted, org, CREATOR, ns.proj, title="Ship the release")
    ns.hidden = b.project(promoted, org, CREATOR, grant=MEMBER)
    ns.task_hidden = b.task(promoted, org, CREATOR, ns.hidden, title="Hidden work")

    ns.conn = _seed_connection(promoted, org, MEMBER)
    ns.agent = _principal(MEMBER, org, agent_connection=ns.conn)
    ns.member = _person(MEMBER, org)
    ns.creator = _person(CREATOR, org)
    ns.watcher = _person(WATCHER, org)
    ns.lead = _person(LEAD, org)
    ns.named_admin = _person(NAMED_ADMIN, org, roles=("admin",))
    ns.outsider = _person(OUTSIDER, org)
    ns.second = _person(SECOND, org)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """Both flags on, a watcher on the task, and no run or bell of the last test."""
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


async def _ask_for(w: Any, call: Any, named: str | None, *, task: str | None = None,
                   also: str | None = None) -> Any:
    """Start a run and ask, with ``for`` when *named* is not None, and with
    ``also_for`` when *also* is not None (SW-121f)."""
    run = await _start(w, call, user=w.agent, task=task or w.task)
    body = _select("Merge it?")
    if named is not None:
        body["for"] = named
    if also is not None:
        body["also_for"] = also
    asked = await _act(call, w.agent, run["id"], **body)
    return run["id"], asked


def watch(w: Any, email: str) -> None:
    """SW-121f. *email* watches the task, so the tests of ``for`` pass. The
    fixture ``w`` deletes each watcher but :data:`WATCHER` before each test."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_task_watchers (organization_id, task_id, watcher) "
            "VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :w) ON CONFLICT DO NOTHING"),
            {"o": w.org, "t": w.task, "w": email})


async def _mine(call: Any, user: Any) -> list[dict[str, Any]]:
    got = await call(user, "GET", "/projects/agent-questions?scope=mine")
    assert got.status_code == 200, got.text
    return got.json()["rows"]


def _bells(w: Any) -> list[str]:
    with w.p.admin_engine.connect() as c:
        return [r[0] for r in c.execute(text(
            "SELECT recipient FROM pm_notifications WHERE kind = 'agent_question' "
            "ORDER BY recipient"))]


def _questions(w: Any) -> int:
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM pm_agent_run_activities WHERE type = 'elicitation'")).scalar())


async def _refused(w: Any, call: Any, named: str, task: str | None = None) -> None:
    """V11: a 422 with the fixed text, and no question, no comment, no bell."""
    _run, asked = await _ask_for(w, call, named, task=task)
    assert asked.status_code == 422, asked.text
    assert asked.json()["detail"] == {
        "error": "ask_for_refused", "message": agent_runs.ASK_FOR_REFUSAL}
    assert named.lower() not in asked.text.lower()
    assert _questions(w) == 0
    assert _bells(w) == []
    with w.p.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT count(*) FROM pm_activities WHERE type = 'comment'")).scalar() == 0


# ═══════════════════════════════════════════════════════════════════════════
# R8: who may be named, and what they may then do
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
class TestTheNamedPerson:

    async def test_a_named_admin_outside_the_circle_sees_it_in_for_me(self, w):
        """F1. The admin is not in the circle. The role lets the agent name them,
        and the question then shows in For me with why ``asked_you``."""
        async with _session(w.p) as call:
            assert await _mine(call, w.named_admin) == []
            run, asked = await _ask_for(w, call, NAMED_ADMIN.upper())
            assert asked.status_code == 201, asked.text
            assert asked.json()["activity"]["content"]["for"] == NAMED_ADMIN
            [row] = await _mine(call, w.named_admin)
            assert row["run_id"] == run and row["why"] == "asked_you"
            assert row["can_answer"] is True
            got = await _act(call, w.named_admin, run, type="prompt", selected=["pg"])
            assert got.status_code == 201, got.text
            assert got.json()["activity"]["in_reply_to"] == asked.json()["activity"]["id"]
            assert await _status(call, w.agent, run) == ("in_progress", "answered")

    async def test_a_named_watcher_answers_and_the_run_gets_it(self, w):
        """F2 and F4. A watcher with no role. Without ``for`` the watcher may not
        answer. Named, the watcher sees it in For me and answers, and the
        agent reads the answer on its run."""
        async with _session(w.p) as call:
            run, asked = await _ask_for(w, call, WATCHER)
            assert asked.status_code == 201, asked.text
            question = asked.json()["activity"]
            [row] = await _mine(call, w.watcher)
            assert row["why"] == "asked_you" and row["can_answer"] is True
            got = await _act(call, w.watcher, run, type="prompt", selected=["pg"])
            assert got.status_code == 201, got.text
            read = await call(w.agent, "GET",
                              f"/projects/agent-runs/{run}?after={question['seq']}")
            assert read.status_code == 200, read.text
            [answer] = [a for a in read.json()["activities"] if a["type"] == "prompt"]
            assert answer["in_reply_to"] == question["id"]
            assert answer["actor"] == WATCHER

    async def test_the_lead_of_the_project_may_be_named(self, w):
        async with _session(w.p) as call:
            _run, asked = await _ask_for(w, call, LEAD)
            assert asked.status_code == 201, asked.text
            [row] = await _mine(call, w.lead)
            assert row["why"] == "asked_you"

    async def test_the_named_person_is_first_also_for_the_creator(self, w):
        """``asked_you`` comes before ``created``."""
        async with _session(w.p) as call:
            _run, asked = await _ask_for(w, call, CREATOR)
            assert asked.status_code == 201, asked.text
            [row] = await _mine(call, w.creator)
            assert row["why"] == "asked_you"

    async def test_waiting_on_me_follows_the_named_person(self, w):
        """The strip and the filter read the same text as For me."""
        async with _session(w.p) as call:
            await _ask_for(w, call, WATCHER)
            got = await call(w.watcher, "GET",
                             f"/projects/{w.proj['id']}/agent-summary")
            assert got.status_code == 200, got.text
            assert got.json()["waiting_on_you"] == 1
            got = await call(w.outsider, "GET",
                             f"/projects/{w.proj['id']}/agent-summary")
            assert got.json()["waiting_on_you"] == 0

    async def test_the_refusal_names_the_named_person(self, w):
        async with _session(w.p) as call:
            run, asked = await _ask_for(w, call, WATCHER)
            assert asked.status_code == 201, asked.text
            got = await _act(call, w.outsider, run, type="prompt", selected=["pg"])
            assert got.status_code == 403, got.text
            assert got.json()["detail"] == ANSWER_REFUSED_FOR.format(
                named=WATCHER, name=MEMBER)

    async def test_a_replay_returns_its_first_row(self, w):
        """R5. A retry of the key writes nothing, and it checks nothing again."""
        async with _session(w.p) as call:
            run = await _start(w, call, user=w.agent, task=w.task)
            key = _key()
            body = {**_select("Merge it?"), "for": WATCHER, "idempotency_key": key}
            first = await _act(call, w.agent, run["id"], **body)
            again = await _act(call, w.agent, run["id"], **body)
            assert (first.status_code, again.status_code) == (201, 200), again.text
            assert again.json()["activity"]["id"] == first.json()["activity"]["id"]
            assert _questions(w) == 1

    async def test_a_later_question_with_no_for_drops_the_named_person(self, w):
        """The name binds the open question only, not the run."""
        async with _session(w.p) as call:
            run, asked = await _ask_for(w, call, WATCHER)
            assert asked.status_code == 201, asked.text
            got = await _act(call, w.member, run, type="prompt", selected=["pg"])
            assert got.status_code == 201, got.text
            again = await _act(call, w.agent, run, **_select("And then?"))
            assert again.status_code == 201, again.text
            assert await _mine(call, w.watcher) == []
            got = await _act(call, w.watcher, run, type="prompt", selected=["pg"])
            assert got.status_code == 403, got.text


@_DB_GATE
class TestV11:
    """V11: a ``for`` outside the rule gets 422 and writes nothing."""

    async def test_a_member_outside_the_circle_with_no_role_gets_422(self, w):
        """F3."""
        async with _session(w.p) as call:
            await _refused(w, call, OUTSIDER)

    async def test_an_address_that_is_no_member_gets_422(self, w):
        async with _session(w.p) as call:
            await _refused(w, call, "nobody@nowhere.test")

    async def test_a_member_of_another_org_gets_422(self, w):
        async with _session(w.p) as call:
            await _refused(w, call, B_ADMIN)

    async def test_a_person_who_cannot_open_the_task_gets_422(self, w):
        """The admin holds the role, and no grant shows them the hidden task."""
        async with _session(w.p) as call:
            await _refused(w, call, BLIND_ADMIN, task=w.task_hidden)

    async def test_for_on_another_type_gets_422(self, w):
        async with _session(w.p) as call:
            run = await _start(w, call, user=w.agent, task=w.task)
            got = await _act(call, w.agent, run["id"], type="thought", body="x",
                             **{"for": WATCHER})
            assert got.status_code == 422, got.text


@_DB_GATE
class TestWithNoFor:
    """With no ``for``, the ask, the lists and the answer rules are as today."""

    async def test_the_question_and_the_rules_stay_as_they_were(self, w):
        async with _session(w.p) as call:
            run, asked = await _ask_for(w, call, None)
            assert asked.status_code == 201, asked.text
            assert "for" not in asked.json()["activity"]["content"]
            assert [r["why"] for r in await _mine(call, w.creator)] == ["created"]
            assert [r["why"] for r in await _mine(call, w.member)] == ["my_agent"]
            for reader in (w.watcher, w.named_admin, w.outsider, w.lead):
                assert await _mine(call, reader) == [], reader.email
            got = await _act(call, w.watcher, run, type="prompt", selected=["pg"])
            assert got.status_code == 403, got.text
            assert got.json()["detail"] == ANSWER_REFUSED.format(name=MEMBER)
        # SW-126 (FM 6): the watcher may not answer, so the watcher gets no bell.
        assert _bells(w) == sorted([CREATOR, MEMBER])


@_DB_GATE
class TestTheBell:

    async def test_the_bell_reaches_the_named_person(self, w):
        """F5. The admin is in no audience of the task. Named, they get the
        bell, and the run's member keeps theirs."""
        async with _session(w.p) as call:
            _run, asked = await _ask_for(w, call, NAMED_ADMIN)
            assert asked.status_code == 201, asked.text
        # SW-126 (FM 6): the watcher is not named, so the watcher gets no bell.
        assert _bells(w) == sorted([CREATOR, MEMBER, NAMED_ADMIN])

    async def test_a_named_watcher_gets_one_bell(self, w):
        async with _session(w.p) as call:
            _run, asked = await _ask_for(w, call, WATCHER.upper())
            assert asked.status_code == 201, asked.text
        assert _bells(w) == sorted([CREATOR, MEMBER, WATCHER])

    async def test_with_the_flag_off_the_named_person_gets_no_bell(
            self, w, monkeypatch):
        """F6. The bell of the named person ships dark with the read routes
        (``AGENT_QUESTIONS_ORGS``). The write and its check stay live."""
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
        async with _session(w.p) as call:
            _run, asked = await _ask_for(w, call, NAMED_ADMIN)
            assert asked.status_code == 201, asked.text
            assert asked.json()["activity"]["content"]["for"] == NAMED_ADMIN
        assert _bells(w) == sorted([MEMBER, WATCHER])
        async with _session(w.p) as call:
            _run, refused = await _ask_for(w, call, OUTSIDER)
            assert refused.status_code == 422, refused.text



# ═══════════════════════════════════════════════════════════════════════════
# R8: SW-121f, a second named person (also_for)
# ═══════════════════════════════════════════════════════════════════════════


async def _refused_also(w: Any, call: Any, named: str, also: str) -> None:
    """A 422 with the fixed text of ``also_for``, and no question, no comment
    and no bell."""
    _run, asked = await _ask_for(w, call, named, also=also)
    assert asked.status_code == 422, asked.text
    assert asked.json()["detail"] == {
        "error": agent_runs.ALSO_FOR_REFUSED, "message": agent_runs.ALSO_FOR_REFUSAL}
    assert also.lower() not in asked.text.lower()
    assert _questions(w) == 0
    assert _bells(w) == []
    with w.p.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT count(*) FROM pm_activities WHERE type = 'comment'")).scalar() == 0


@_DB_GATE
class TestAlsoFor:
    """SW-121f (Q24g choice (d)). ``also_for`` names a second person beside
    ``for``. The flag ``AGENT_ANSWER_ADDRESSEE_ORGS`` is off here, as on
    ``main``: the key is checked, stored and listed, and it gives no right.
    ``test_answer_addressee_r8.py`` holds the cases with the flag on."""

    async def test_also_for_is_stored_and_both_people_see_it_in_for_me(
            self, w, monkeypatch):
        """F11. Both named people read ``why`` ``asked_you``. The second person
        has no right with the flag off, so ``can_answer`` is false for them."""
        monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", "")
        watch(w, SECOND)
        async with _session(w.p) as call:
            run, asked = await _ask_for(w, call, LEAD, also=SECOND.upper())
            assert asked.status_code == 201, asked.text
            content = asked.json()["activity"]["content"]
            assert (content["for"], content["also_for"]) == (LEAD, SECOND)
            [lead] = await _mine(call, w.lead)
            [second] = await _mine(call, w.second)
        assert lead["run_id"] == run and lead["why"] == "asked_you"
        assert second["run_id"] == run and second["why"] == "asked_you"
        assert second["can_answer"] is False
        # The bell does not add the second person (narrowed out of SW-121f).
        assert SECOND not in _bells(w)

    async def test_an_also_for_that_is_the_run_member_gets_422(self, w):
        """F8. A member never approves their own run."""
        async with _session(w.p) as call:
            await _refused_also(w, call, LEAD, MEMBER)

    async def test_an_also_for_that_fails_a_test_of_for_gets_422(self, w):
        """F9. The outsider is not in the circle and holds no role."""
        async with _session(w.p) as call:
            await _refused_also(w, call, LEAD, OUTSIDER)
            await _refused_also(w, call, LEAD, "nobody@nowhere.test")
            await _refused_also(w, call, LEAD, B_ADMIN)

    async def test_an_also_for_equal_to_for_gets_422(self, w):
        """F10. The same person twice is no second person."""
        async with _session(w.p) as call:
            await _refused_also(w, call, LEAD, LEAD.upper())

    async def test_also_for_with_giver_only_gets_422(self, w):
        """F13. The orchestrator reading of Q24c: a flag flip, a production act,
        money or identity stays with the person in ``for``. So a question with
        ``giver_only`` names no second person, and nothing is written."""
        watch(w, SECOND)
        async with _session(w.p) as call:
            run = await _start(w, call, user=w.agent, task=w.task)
            got = await _act(call, w.agent, run["id"], **_select("Flip it?"),
                             **{"for": LEAD, "also_for": SECOND, "giver_only": "flag_flip"})
        assert got.status_code == 422, got.text
        assert got.json()["detail"] == agent_runs.ALSO_FOR_GIVER_ONLY_REFUSAL
        assert _questions(w) == 0
        assert _bells(w) == []

    async def test_also_for_needs_for_and_a_question(self, w):
        async with _session(w.p) as call:
            run, alone = await _ask_for(w, call, None, also=WATCHER)
            assert alone.status_code == 422, alone.text
            thought = await _act(call, w.agent, run, type="thought", body="x",
                                 also_for=WATCHER)
            assert thought.status_code == 422, thought.text
        assert _questions(w) == 0

    async def test_with_the_flag_off_also_for_gives_no_answer_right(self, w, monkeypatch):
        """F12. The dark rule of SW-121f. With the flag off, the second person
        gets the refusal of ``main``: the same status and the same text as
        when the question does not name them."""
        monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", "")
        watch(w, SECOND)
        async with _session(w.p) as call:
            plain, asked = await _ask_for(w, call, LEAD)
            assert asked.status_code == 201, asked.text
            on_main = await _act(call, w.second, plain, type="prompt", selected=["pg"])
            with w.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM pm_agent_runs"))
            named, asked = await _ask_for(w, call, LEAD, also=SECOND)
            assert asked.status_code == 201, asked.text
            got = await _act(call, w.second, named, type="prompt", selected=["pg"])
            read = await call(w.second, "GET", f"/projects/agent-runs/{named}")
            status = await _status(call, w.agent, named)
        assert on_main.status_code == 403, on_main.text
        assert (got.status_code, got.json()) == (on_main.status_code, on_main.json())
        assert got.json()["detail"] == ANSWER_REFUSED_FOR.format(named=LEAD, name=MEMBER)
        assert read.json()["run"]["can_answer"] is False
        assert status == ("awaiting", "awaiting")
