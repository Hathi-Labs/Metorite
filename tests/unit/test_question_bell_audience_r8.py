"""WS-MCP SW-126 — the bell of a question comes from the answer set (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §5.13, failure mode 6 and
slice SW-126. Metorite task 4828, FMEA task 4823.

The failure. The bell of a question went to ``task_audience()`` (assignees and
watchers), the creator and the addressee. The answer set
(``agent_runs.person_may_answer_sql``) is the member, the creator, the
assignees and the addressee. So a watcher got a bell and then a 403, and two
texts said who a question is for.

The fix. With ``AGENT_QUESTIONS_ORGS`` on, ``agent_runs.question_audience``
keeps each offered address that the answer set names, through the texts that
For me reads. The ``ask_on_task`` text (``tools.ASK_AUDIENCE_TEXT``) says the
same and names the flag. With the flag off, the bell is as before.

This file holds the bell row in depth. The matrix (``test_signal_matrix_r8.py``,
SW-128) holds its cells ``viewer x bell`` and ``admin x bell``, and SW-126
flips them. This file adds the creator, the assignee and the named cases.

Run on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_question_bell_audience_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``.

* B1. ``G`` ``_comment``: the flag-on branch sends ``task_audience()`` again.
  ``test_the_bell_is_for_me_for_each_actor`` (the watcher cell).
* B2. ``G`` ``question_audience``: keep every offered address.
  ``test_the_audience_drops_an_offered_address_that_may_not_answer``. The
  route offers only people whom the answer set names, so the row test
  cannot see B2.
* B3. ``G`` ``_comment``: drop the addressee from the pool.
  ``test_the_bell_is_for_me_for_each_actor`` (the named cases).
* B4. ``G`` ``_comment``: the flag-off branch reads the answer set.
  ``test_with_the_flag_off_the_bell_is_as_before``.

SW-121e (task 5041, ``agent_coordination.md`` §5.13.8, Q24d). With
``AGENT_ANSWER_ADDRESSEE_ORGS`` on, the bell of an addressed question reaches
the addressee and each active stand-in of the addressee (with
``AGENT_ANSWER_STAND_INS_ORGS`` on too). The run's member, the creator and
the assignees get none. ``TestTheNarrowedBell`` holds it.

* B5. ``G`` ``_with_stand_ins``: the pool adds no stand-in.
  ``test_with_both_flags_on_the_bell_is_the_addressee_and_the_stand_in``.
* B6. ``G`` ``_bell_rule``: the role of a stand-in is ``TRUE``, not the
  database. ``test_a_stand_in_with_no_role_in_the_database_gets_no_bell``.
* B7. ``G`` ``question_audience``: keep the run's member on an addressed
  question. ``test_with_both_flags_on_the_bell_is_the_addressee_and_the_stand_in``.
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
from gateway.routes.projects import agent_runs
from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit._tenant_ladder import tenant_engine_scope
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

MEMBER = "sw126-member@bell.test"
CREATOR = "sw126-creator@bell.test"
ASSIGNEE = "sw126-assignee@bell.test"
#: Watches the task. Not in the answer set unless named.
WATCHER = "sw126-watcher@bell.test"
#: Holds the role admin. In the role half of the answer set, so no bell.
ADMIN = "sw126-admin@bell.test"
#: Sees the task through the org grant. In no set.
VIEWER = "sw126-viewer@bell.test"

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
    _role(promoted, org, ADMIN, "admin")
    ns.proj = b.project(promoted, org, CREATOR, grant="org")
    ns.task = b.task(promoted, org, CREATOR, ns.proj, assignee=ASSIGNEE,
                     title="Bell audience")
    ns.conn = _seed_connection(promoted, org, MEMBER)
    ns.agent = _principal(MEMBER, org, agent_connection=ns.conn)
    ns.people = {who: _person(who, org, roles=("admin",) if who == ADMIN else ())
                 for who in EVERYONE}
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


async def _ask(w: Any, call: Any, named: str | None) -> str:
    run = await _start(w, call, user=w.agent, task=w.task)
    body = _select("Merge it?")
    if named is not None:
        body["for"] = named
    asked = await _act(call, w.agent, run["id"], **body)
    assert asked.status_code == 201, asked.text
    return run["id"]


def _bells(w: Any) -> set[str]:
    with w.p.admin_engine.connect() as c:
        return {r[0] for r in c.execute(text(
            "SELECT recipient FROM pm_notifications WHERE kind = 'agent_question'"))}


async def _for_me(call: Any, w: Any) -> set[str]:
    """Each actor whose For me lists the open question."""
    listed = set()
    for who, person in w.people.items():
        got = await call(person, "GET", "/projects/agent-questions?scope=mine")
        assert got.status_code == 200, got.text
        if got.json()["rows"]:
            listed.add(who)
    return listed


class TestTheOneText:

    def test_the_audience_reads_the_texts_of_for_me(self) -> None:
        source = inspect.getsource(agent_runs.question_audience)
        assert "person_may_answer_sql(" in source and "listed_question_sql(" in source
        assert "question_audience(" in inspect.getsource(agent_runs._comment)

    def test_the_ask_text_names_the_flag(self) -> None:
        from agent_edge import tools

        assert "AGENT_QUESTIONS_ORGS" in tools.ASK_AUDIENCE_TEXT
        assert tools.ASK_AUDIENCE_TEXT in tools.TOOLS["ask_on_task"].description


@_DB_GATE
class TestTheBellRow:

    @pytest.mark.parametrize("named", [None, WATCHER, ADMIN, ASSIGNEE])
    async def test_the_bell_is_for_me_for_each_actor(self, w, named):
        """The bell row. For each actor, a bell iff For me lists the question.
        A watcher and an admin get a bell only when named."""
        async with _session(w.p) as call:
            await _ask(w, call, named)
            listed = await _for_me(call, w)
        expected = {MEMBER, CREATOR, ASSIGNEE} | ({named} if named else set())
        assert listed == expected
        assert _bells(w) == expected

    async def test_a_watcher_with_no_bell_gets_403(self, w):
        """FM 6, the effect. The answer set refuses the watcher, so the bell
        does not call them."""
        async with _session(w.p) as call:
            run = await _ask(w, call, None)
            got = await _act(call, w.people[WATCHER], run, type="prompt", selected=["pg"])
        assert got.status_code == 403, got.text
        assert WATCHER not in _bells(w)

    async def test_with_the_flag_off_the_bell_is_as_before(self, w, monkeypatch):
        """With the flag off, the bell is the member and ``task_audience()``,
        and the person in ``for`` gets none (AP-16 ships dark)."""
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
        async with _session(w.p) as call:
            await _ask(w, call, ADMIN)
        assert _bells(w) == {MEMBER, ASSIGNEE, WATCHER}

    async def test_the_audience_drops_an_offered_address_that_may_not_answer(self, w):
        """B2. The filter decides, and the pool only offers. A watcher, a
        viewer and an unnamed admin are offered, and each one drops out."""
        from gateway.db import tenant_session

        async with _session(w.p) as call:
            rid = await _ask(w, call, None)
        run = SimpleNamespace(id=rid, member_email=MEMBER)
        offered = [WATCHER, VIEWER, ADMIN, ASSIGNEE.upper(), CREATOR, None, ""]
        async with (tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)),
                    tenant_session(w.org) as db):
            got = await agent_runs.question_audience(db, run, offered)
        assert sorted(got) == sorted([MEMBER, ASSIGNEE, CREATOR])


@_DB_GATE
class TestTheNoDeciderLine:
    """Task 5270 (owner ask). A question with no ``for`` reaches For me of the
    member, the creator and the assignees only. The answer of the write names
    them in ``for_me``, from the text of the bell, so the line and For me
    agree. Mutations (R7): ``G`` ``no_decider_audience`` returns the list for
    a question with ``for`` too (``test_a_named_question_has_no_line``), or
    offers the watchers (``test_the_line_is_for_me``)."""

    async def _asked(self, w: Any, call: Any, named: str | None) -> Any:
        run = await _start(w, call, user=w.agent, task=w.task)
        body = _select("Merge it?")
        if named is not None:
            body["for"] = named
        asked = await _act(call, w.agent, run["id"], **body)
        assert asked.status_code == 201, asked.text
        return asked.json()

    async def test_the_line_is_for_me(self, w):
        async with _session(w.p) as call:
            answer = await self._asked(w, call, None)
            listed = await _for_me(call, w)
        assert set(answer[agent_runs.FOR_ME_KEY]) == listed == {MEMBER, CREATOR, ASSIGNEE}
        assert answer[agent_runs.FOR_ME_KEY][0] == MEMBER

    async def test_a_named_question_has_no_line(self, w):
        async with _session(w.p) as call:
            answer = await self._asked(w, call, ADMIN)
        assert answer[agent_runs.FOR_ME_KEY] is None

    async def test_with_the_flag_off_there_is_no_line(self, w, monkeypatch):
        """For me is off, so no line names it."""
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
        async with _session(w.p) as call:
            answer = await self._asked(w, call, None)
        assert answer[agent_runs.FOR_ME_KEY] is None

    async def test_a_replay_has_no_line(self, w):
        """A replay with the same key reads the state of now, not of the first
        write, so it gets no line. Mutation: drop the ``written.created`` test
        in ``post_agent_activity``."""
        async with _session(w.p) as call:
            run = await _start(w, call, user=w.agent, task=w.task)
            body = {**_select("Merge it?"), "idempotency_key": "k-5270-replay"}
            first = await _act(call, w.agent, run["id"], **body)
            again = await _act(call, w.agent, run["id"], **body)
        assert first.status_code == 201, first.text
        assert first.json()[agent_runs.FOR_ME_KEY]
        assert again.json()["created"] is False, again.text
        assert again.json()[agent_runs.FOR_ME_KEY] is None

    async def test_a_thought_has_no_line(self, w):
        async with _session(w.p) as call:
            run = await _start(w, call, user=w.agent, task=w.task)
            got = await _act(call, w.agent, run["id"], type="thought", body="Working.")
        assert got.status_code == 201, got.text
        assert got.json()[agent_runs.FOR_ME_KEY] is None


# ═══════════════════════════════════════════════════════════════════════════
# SW-121e: the narrowed bell (Q24d)
# ═══════════════════════════════════════════════════════════════════════════


def _rule_flags(monkeypatch: Any, *, addressee: bool, stand_ins: bool) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_answer_addressee_orgs", "*" if addressee else "")
    monkeypatch.setattr(settings, "agent_answer_stand_ins_orgs", "*" if stand_ins else "")


def _stand_ins(w: Any, giver: str, *stand_ins: str) -> None:
    """The active records of *giver*, and no other record."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_answer_stand_ins"))
        for who in stand_ins:
            c.execute(text(
                "INSERT INTO pm_answer_stand_ins (organization_id, giver, stand_in)"
                " VALUES (CAST(:o AS uuid), :g, :s)"), {"o": w.org, "g": giver, "s": who})


@pytest.fixture
def narrowed(w):
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_answer_stand_ins"))
    yield w
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_answer_stand_ins"))


@_DB_GATE
class TestTheNarrowedBell:
    """The question names :data:`WATCHER`. :data:`ADMIN` holds the role admin
    in the database and is a stand-in of the watcher."""

    async def test_with_both_flags_on_the_bell_is_the_addressee_and_the_stand_in(
            self, narrowed, monkeypatch):
        w = narrowed
        _rule_flags(monkeypatch, addressee=True, stand_ins=True)
        _stand_ins(w, WATCHER, ADMIN)
        async with _session(w.p) as call:
            await _ask(w, call, WATCHER)
            listed = await _for_me(call, w)
        assert _bells(w) == listed == {WATCHER, ADMIN}

    async def test_with_the_addressee_flag_only_the_bell_is_the_addressee(
            self, narrowed, monkeypatch):
        w = narrowed
        _rule_flags(monkeypatch, addressee=True, stand_ins=False)
        _stand_ins(w, WATCHER, ADMIN)
        async with _session(w.p) as call:
            await _ask(w, call, WATCHER)
            listed = await _for_me(call, w)
        assert _bells(w) == listed == {WATCHER}

    async def test_a_stand_in_with_no_role_in_the_database_gets_no_bell(
            self, narrowed, monkeypatch):
        """The record names :data:`VIEWER`, who holds no role in the
        database. A bell recipient has no session, so the database decides."""
        w = narrowed
        _rule_flags(monkeypatch, addressee=True, stand_ins=True)
        _stand_ins(w, WATCHER, VIEWER, ADMIN)
        async with _session(w.p) as call:
            await _ask(w, call, WATCHER)
            listed = await _for_me(call, w)
        assert _bells(w) == listed == {WATCHER, ADMIN}

    async def test_a_stand_in_who_is_the_runs_member_gets_no_bell_and_no_row(
            self, narrowed, monkeypatch):
        """Q24h. The record names :data:`MEMBER`, the run's member, who holds
        the role admin in the database. The member gets no bell and no row."""
        w = narrowed
        _rule_flags(monkeypatch, addressee=True, stand_ins=True)
        _stand_ins(w, WATCHER, MEMBER)
        _role(w.p, w.org, MEMBER, "admin")
        try:
            async with _session(w.p) as call:
                await _ask(w, call, WATCHER)
                member = _person(MEMBER, w.org, roles=("admin",))
                got = await call(member, "GET", "/projects/agent-questions?scope=mine")
                assert got.status_code == 200, got.text
                rows = got.json()["rows"]
            assert _bells(w) == {WATCHER}
            assert rows == []
        finally:
            with w.p.admin_engine.begin() as c:
                c.execute(text(
                    "DELETE FROM user_role WHERE user_id IN"
                    " (SELECT id FROM app_user WHERE email = :e)"), {"e": MEMBER})

    async def test_a_giver_only_question_gives_the_stand_in_no_bell(
            self, narrowed, monkeypatch):
        w = narrowed
        _rule_flags(monkeypatch, addressee=True, stand_ins=True)
        _stand_ins(w, WATCHER, ADMIN)
        async with _session(w.p) as call:
            run = await _start(w, call, user=w.agent, task=w.task)
            asked = await _act(call, w.agent, run["id"], **{
                **_select("Flip the flag?"), "for": WATCHER, "giver_only": "flag_flip"})
            assert asked.status_code == 201, asked.text
            listed = await _for_me(call, w)
        assert _bells(w) == listed == {WATCHER}

    @pytest.mark.parametrize("state", ["expired", "revoked"])
    async def test_an_expired_or_revoked_record_gives_no_bell(
            self, narrowed, monkeypatch, state):
        w = narrowed
        _rule_flags(monkeypatch, addressee=True, stand_ins=True)
        _stand_ins(w, WATCHER, ADMIN)
        with w.p.admin_engine.begin() as c:
            if state == "expired":
                # A record is kept as written, so the past comes in at INSERT.
                c.execute(text("DELETE FROM pm_answer_stand_ins"))
                c.execute(text(
                    "INSERT INTO pm_answer_stand_ins"
                    " (organization_id, giver, stand_in, created_at, expires_at)"
                    " VALUES (CAST(:o AS uuid), :g, :s,"
                    " now() - interval '2 hours', now() - interval '1 hour')"),
                    {"o": w.org, "g": WATCHER, "s": ADMIN})
            else:
                c.execute(text(
                    "UPDATE pm_answer_stand_ins SET revoked_at = now(), revoked_by = :g"),
                    {"g": WATCHER})
        async with _session(w.p) as call:
            await _ask(w, call, WATCHER)
            listed = await _for_me(call, w)
        assert _bells(w) == listed == {WATCHER}

    async def test_a_question_with_no_for_rings_as_before(self, narrowed, monkeypatch):
        w = narrowed
        _rule_flags(monkeypatch, addressee=True, stand_ins=True)
        _stand_ins(w, WATCHER, ADMIN)
        async with _session(w.p) as call:
            await _ask(w, call, None)
            listed = await _for_me(call, w)
        assert _bells(w) == listed == {MEMBER, CREATOR, ASSIGNEE}

    async def test_with_the_flag_off_the_record_gives_no_bell(self, narrowed, monkeypatch):
        w = narrowed
        _rule_flags(monkeypatch, addressee=False, stand_ins=False)
        _stand_ins(w, WATCHER, ADMIN)
        async with _session(w.p) as call:
            await _ask(w, call, WATCHER)
        assert _bells(w) == {MEMBER, CREATOR, ASSIGNEE, WATCHER}
