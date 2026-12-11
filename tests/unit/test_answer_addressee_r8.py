"""SW-120 (task 4819, EA-18f): the addressee's answer is the run's answer, and a
read shows whom a question is for.

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.3 item 1: "the run's
member, or the addressee of that question" answered. AP-16 (task 4346, D239)
lets ``ask_on_task`` name the person in ``for``.

The live fault (run ``326f5563``, 2026-12-01): the member answered question 1.
The agent asked question 2 for Vijay, and Vijay answered. ``answer`` still named
the member's first answer, so the box watcher saw no new answer.

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds. The world is the one of
``test_agent_ask_for_r8.py``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_answer_addressee_r8.py -v -rs

**The mutations (R7).** Each one turns the named test red. ``F`` is
``routes/projects/filters.py``, ``R`` is ``routes/projects/agent_runs.py`` and
``E`` is ``agent_edge/tools.py``.

* M1. ``F`` ``live_answer_sql``: drop the addressee arm.
  ``test_the_addressee_answer_is_the_run_answer``.
* M2. ``F`` ``live_answer_sql``: test ``for`` of the open question, not of
  ``in_reply_to``. ``test_the_addressee_answer_is_the_run_answer``.
* M3. ``F`` ``live_answer_sql``: let any person answer.
  ``test_an_admin_answer_is_never_the_run_answer``.
* M4. ``F`` ``live_answer_sql``: ``changeable`` drops the member test.
  ``test_the_member_cannot_withdraw_the_addressee_answer``.
* M5. ``E`` ``_question`` or ``run_activity``: drop ``for`` (SW-123 code).
  ``test_a_read_shows_whom_a_question_is_for``.
* M6. ``R`` the runs wire: send ``answer`` with the flag off.
  ``test_with_the_flag_off_the_wire_is_unchanged``.

**SW-121 (task 4825, spec §5.13.8).** With ``AGENT_ANSWER_ADDRESSEE_ORGS`` on,
only the addressee answers an addressed question. One named mutation for each
row of the rule table that names no stand-in, and for each rule that SW-121
builds. ``T`` is ``tests/unit/test_answerer_one_text.py``, and ``A`` is
``routes/projects/analytics_waiting.py``.

* M7. Row "the addressee": ``R`` ``answer_right`` drops the ``addressee`` arm.
  ``test_rule_the_addressee_answers_with_the_stamp``.
* M8. Row "the run's member": ``R`` ``answer_right`` lets the member answer an
  addressed question with the flag on.
  ``test_rule_the_member_gets_403_and_the_run_stays_awaiting``.
* M9. Row "the creator, an assignee": ``R`` ``answer_right`` keeps the
  ``creator`` or ``assigned`` arm for an addressed question.
  ``test_rule_the_creator_and_an_assignee_get_403``.
* M10. Row "an owner, admin or manager": ``R`` ``answer_right`` keeps the role
  arm for an addressed question. ``test_rule_an_unnamed_admin_gets_403``.
* M11. Row "any other member": ``R`` ``_refuse_an_outside_answer`` gives the
  old text of ``ANSWER_REFUSED_FOR``. ``test_rule_another_member_gets_403``.
* M12. Row "cannot see the task": ``R`` ``post_agent_activity`` runs the rule
  before ``_load_visible_run``. ``test_rule_a_member_who_cannot_see_gets_404``.
* M13. Rule 1: ``R`` ``answer_right`` tests the run's member before the
  addressee. ``test_rule_the_addressee_who_is_the_member_answers``.
* M14. ``R`` ``answer_right`` binds a question with no ``for``.
  ``test_rule_a_question_with_no_for_is_as_on_main``.
* M15. Rule 6: ``R`` ``record_outside_decision`` drops the addressed test.
  ``test_rule_the_outside_decision_on_an_addressed_question_is_409``.
* M16. Rule 7: ``R`` ``replace_agent_answer`` skips ``answer_right``.
  ``test_rule_a_replace_by_a_person_who_lost_the_right_gets_403``.
* M17. Rule 7: ``F`` ``answer_taker_sql`` names the run's member on an
  addressed question. ``test_rule_the_addressee_takes_back_own_answer``.
* M18. Item 8: ``F`` ``steers`` reads the flag of today, not
  ``content.rule_bound``. ``test_a_flag_off_answer_keeps_steers_null``.
* M19. Item 2: ``ActivityIn`` takes a stamp key from the body.
  ``test_a_body_with_a_stamp_key_changes_no_stamp``.
* M20. ``F`` ``answer_addressee_only`` ignores ``AGENT_QUESTIONS_ORGS``.
  ``TestTheFlag.test_the_flag_needs_agent_questions``.
* M21. Any of M7 to M18 with the flag off.
  ``test_with_the_addressee_flag_off_each_case_is_as_on_main``.
* M22. ``agent_questions`` or ``_comment`` ignore the flag (SW-121e).
  ``test_for_me_and_the_bell_follow_the_rule_in_both_states``.
* M23. ``R`` ``_stamp_answer`` drops the refusal, so a door that writes a
  prompt with no rule of its own answers for the member.
  ``test_rule_the_member_start_on_an_addressed_question_gets_403``.
* M24. ``F`` ``answerer_sql`` or ``answer_taker_sql`` keys the stamp arm on
  ``answered_as`` and not on ``rule_bound``.
  ``test_a_flag_off_answer_stays_live_after_the_flip``.
* M25. ``A`` ``analytics_waiting._questions`` drops ``person``.
  ``test_analytics_waiting_names_the_addressee_with_the_flag_on``.

**SW-121f (task 5042, Q24g choice (d)).** A question may name a second person
in ``also_for``. With the flag on, both named people answer as ``addressee``.

* M26. ``R`` ``_answer_right_of`` drops the ``also_for`` arm.
  ``test_rule_both_named_people_answer_with_the_stamp``.
* M27. ``R`` ``_answer_right_of`` gives the ``also_for`` arm with the flag off.
  ``test_with_the_flag_off_also_for_is_as_on_main`` and
  ``test_agent_ask_for_r8.py::TestAlsoFor::test_with_the_flag_off_also_for_gives_no_answer_right``.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")
pytest.importorskip("agent_edge", reason="agent edge not installed")

from acb_common import get_settings
from agent_edge import tools as edge_tools
from gateway.routes.projects import agent_runs, filters
from sqlalchemy import text

from tests.unit.test_agent_ask_for_r8 import (  # noqa: F401 — fixtures
    ANSWER_REFUSED,
    ANSWER_REFUSED_FOR,
    B_ADMIN,
    BLIND_ADMIN,
    CREATOR,
    LEAD,
    MEMBER,
    NAMED_ADMIN,
    OUTSIDER,
    SECOND,
    _ask_for,
    _bells,
    _mine,
    _person,
    watch,
    world,
)
from tests.unit.test_agent_ask_for_r8 import w as ask_for_w  # noqa: F401 — a fixture
from tests.unit.test_agent_runs_r8 import _act, _key, _select, _session, _status
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)


@pytest.fixture
def on(ask_for_w, monkeypatch):  # noqa: F811 — a fixture
    """The world of AP-16, with ``agent_answer_change_enabled`` on."""
    monkeypatch.setattr(get_settings(), "agent_answer_change_enabled", True)
    return ask_for_w


async def _run(w: Any, call: Any, run: str) -> dict[str, Any]:
    got = await call(w.agent, "GET", f"/projects/agent-runs/{run}")
    assert got.status_code == 200, got.text
    return got.json()


async def _listed(w: Any, call: Any, run: str) -> dict[str, Any]:
    got = await call(w.agent, "GET", "/projects/agent-runs")
    assert got.status_code == 200, got.text
    rows = [r for r in got.json()["rows"] if r["id"] == run]
    assert len(rows) == 1, rows
    return rows[0]


async def _answer(call: Any, user: Any, run: str, question: str) -> str:
    """A person answers. The server sets ``in_reply_to`` to the open question,
    and the test checks that it is *question*."""
    sent = await _act(call, user, run, type="prompt", selected=["pg"])
    assert sent.status_code == 201, sent.text
    assert sent.json()["activity"]["in_reply_to"] == question, sent.json()
    return sent.json()["activity"]["id"]


async def _ask_again(w: Any, call: Any, run: str, named: str | None) -> str:
    body = _select("And the second step?")
    if named is not None:
        body["for"] = named
    asked = await _act(call, w.agent, run, **body)
    assert asked.status_code == 201, asked.text
    return asked.json()["activity"]["id"]


async def _first_answered(w: Any, call: Any) -> tuple[str, str]:
    """The live shape: question 1 has no ``for``, and the member answers it.
    Returns the run and the member's answer."""
    run, asked = await _ask_for(w, call, None)
    assert asked.status_code == 201, asked.text
    mine = await _answer(call, w.member, run, asked.json()["activity"]["id"])
    # The agent reads the answer, as a real agent does before it asks again.
    await _run(w, call, run)
    return run, mine


# ═══════════════════════════════════════════════════════════════════════════
# Gap 1: the run's answer
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
async def test_the_addressee_answer_is_the_run_answer(on) -> None:
    """Acceptance 1, the run of 2026-12-01. Both reads name the new answer."""
    async with _session(on.p) as call:
        run, mine = await _first_answered(on, call)
        q2 = await _ask_again(on, call, run, LEAD)
        theirs = await _answer(call, on.lead, run, q2)
        got = (await _run(on, call, run))["run"]["answer"]
        listed = (await _listed(on, call, run))["answer"]
    assert got is not None and got["id"] == theirs, (got, mine, theirs)
    assert listed is not None and listed["id"] == theirs, (listed, mine, theirs)


@_DB_GATE
async def test_an_admin_answer_is_never_the_run_answer(on) -> None:
    """Acceptance 2. An admin may answer (D-EA-14), but the admin is neither
    the member nor the addressee, so the answer stays the member's."""
    async with _session(on.p) as call:
        run, mine = await _first_answered(on, call)
        q2 = await _ask_again(on, call, run, LEAD)
        await _answer(call, on.named_admin, run, q2)
        got = (await _run(on, call, run))["run"]["answer"]
    assert got is not None and got["id"] == mine, (got, mine)


@_DB_GATE
async def test_the_member_cannot_withdraw_the_addressee_answer(on) -> None:
    """``changeable`` is the member's right to take an answer back (SW-43).
    The addressee's answer is not the member's, so it reads false, and the
    withdraw route refuses it. Who may answer is unchanged."""
    async with _session(on.p) as call:
        run, asked = await _ask_for(on, call, LEAD)
        assert asked.status_code == 201, asked.text
        theirs = await _answer(call, on.lead, run, asked.json()["activity"]["id"])
        got = (await call(on.member, "GET", f"/projects/agent-runs/{run}")).json()
        withdraw = await call(on.member, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                              {"answer_id": theirs, "idempotency_key": _key()})
    answer = got["run"]["answer"]
    assert answer is not None and answer["id"] == theirs, answer
    assert answer["changeable"] is False, answer
    assert withdraw.status_code == 409, withdraw.text


# ═══════════════════════════════════════════════════════════════════════════
# Gap 2: whom a question is for
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
async def test_a_read_shows_whom_a_question_is_for(on) -> None:
    """Acceptance 3. ``get_agent_run`` (the activities and the open question)
    and ``list_agent_runs`` (the open question) carry ``for``: the address on
    an addressed question, null on one that is not. SW-123 (task 4826) built
    the edge half from ``content``. This test reads it end to end over the
    real gateway reads."""
    async with _session(on.p) as call:
        run, asked = await _ask_for(on, call, LEAD)
        assert asked.status_code == 201, asked.text
        addressed = await _run(on, call, run)
        listed = await _listed(on, call, run)
        plain_run, plain = await _ask_for(on, call, None, task=on.task_hidden)
        assert plain.status_code == 201, plain.text
        unaddressed = await _run(on, call, plain_run)

    def asked_of(body: dict[str, Any]) -> dict[str, Any]:
        found = [a for a in body["activities"] if a["type"] == "elicitation"]
        assert len(found) == 1, found
        return found[0]

    # The gateway keeps the address in ``content`` (AP-16).
    assert asked_of(addressed)["content"].get("for") == LEAD
    assert asked_of(unaddressed)["content"].get("for") is None
    # The edge, as get_agent_run and list_agent_runs give it to an agent.
    assert edge_tools.run_activity(asked_of(addressed))["for"] == LEAD
    assert edge_tools.agent_run(addressed["run"])["open_question"]["for"] == LEAD
    assert edge_tools.agent_run(listed)["open_question"]["for"] == LEAD
    assert edge_tools.run_activity(asked_of(unaddressed))["for"] is None
    assert edge_tools.agent_run(unaddressed["run"])["open_question"]["for"] is None


@_DB_GATE
async def test_with_the_flag_off_the_wire_is_unchanged(ask_for_w) -> None:  # noqa: F811
    """Acceptance 4 (the SW-43 rule). With ``agent_answer_change_enabled``
    off, no read gains ``answer``, also after the addressee answers."""
    w = ask_for_w
    assert not get_settings().agent_answer_change_enabled
    async with _session(w.p) as call:
        run, asked = await _ask_for(w, call, LEAD)
        assert asked.status_code == 201, asked.text
        await _answer(call, w.lead, run, asked.json()["activity"]["id"])
        body = await _run(w, call, run)
        listed = await _listed(w, call, run)
    assert "answer" not in body["run"] and "answer" not in listed
    assert "answer" not in edge_tools.agent_run(body["run"])


# ═══════════════════════════════════════════════════════════════════════════
# SW-121: only the addressee answers an addressed question (spec §5.13.8)
# ═══════════════════════════════════════════════════════════════════════════

#: The code of the 403 of the rule table (spec §5.13.8, rule 5).
ADDRESSEE_ONLY = "answer_addressee_only"


def _flag(monkeypatch: Any, on: bool) -> None:
    """``AGENT_ANSWER_ADDRESSEE_ORGS``: ``*`` or empty. The world keeps
    ``AGENT_QUESTIONS_ORGS`` at ``*``, so the flag acts."""
    monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", "*" if on else "")


@pytest.fixture
def strict(on, monkeypatch):
    """The world of AP-16, the answer field on, and the SW-121 flag on."""
    _flag(monkeypatch, True)
    return on


@pytest.fixture
def loose(on, monkeypatch):
    """The same world with the SW-121 flag off, as on ``main``."""
    _flag(monkeypatch, False)
    return on


def _refused_as_addressee_only(sent: Any) -> None:
    assert sent.status_code == 403, sent.text
    detail = sent.json()["detail"]
    assert detail["error"] == ADDRESSEE_ONLY, detail
    # Rule 5: the message names the addressee, and asks for a comment.
    assert LEAD in detail["message"] and "comment" in detail["message"], detail


def _row(w: Any, activity: str) -> dict[str, Any]:
    """The stored ``content`` of one activity, read as the owner of the table."""
    with w.p.admin_engine.connect() as c:
        got = c.execute(text(
            "SELECT content FROM pm_agent_run_activities WHERE id = CAST(:a AS uuid)"),
            {"a": activity}).scalar()
    assert got is not None, activity
    return dict(got)


def _prompts(w: Any, run: str) -> int:
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM pm_agent_run_activities"
            " WHERE run_id = CAST(:r AS uuid) AND type = 'prompt'"), {"r": run}).scalar())


async def _send(call: Any, user: Any, run: str, **body: Any) -> Any:
    return await _act(call, user, run, type="prompt", selected=["pg"], **body)


async def _asked(w: Any, call: Any, named: str | None, *, task: str | None = None,
                 also: str | None = None) -> tuple[str, str]:
    run, asked = await _ask_for(w, call, named, task=task, also=also)
    assert asked.status_code == 201, asked.text
    return run, asked.json()["activity"]["id"]


def _clear_runs(w: Any) -> None:
    """No run of the last step, so the next ask starts a new run on the task."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))


@contextmanager
def _assignee(w: Any, email: str):
    """*email* is an assignee of the task for the length of the block."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by)"
            " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a, :e)"),
            {"o": w.org, "t": w.task, "a": email, "e": CREATOR})
    try:
        yield
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "DELETE FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)"
                " AND assignee = :a"), {"t": w.task, "a": email})


class TestTheFlag:
    """Hermetic. The one reader of the flag (spec §5.13.8, "The flag")."""

    def test_the_flag_needs_agent_questions(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", "*")
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
        assert not filters.answer_addressee_only("org-1")
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "org-1")
        assert filters.answer_addressee_only("org-1")
        assert not filters.answer_addressee_only("org-2")
        assert not filters.answer_addressee_only(None)
        monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", "")
        assert not filters.answer_addressee_only("org-1")

    def test_the_stamp_keys_are_not_in_the_body(self) -> None:
        """Item 2. Only the server writes the stamp. The body cannot hold it."""
        fields = set(agent_runs.ActivityIn.model_fields) | {"for"}
        for key in ("answered_as", "on_behalf_of", "stand_in_id", "rule_bound", "steers"):
            assert key not in fields, key
        assert agent_runs.ActivityIn.model_config.get("extra") == "forbid"


@_DB_GATE
async def test_rule_the_addressee_answers_with_the_stamp(strict) -> None:
    """Row 1. The addressee gets 201, the stamp ``addressee``, and ``steers``
    true on the activity and on the run's answer."""
    async with _session(strict.p) as call:
        run, q = await _asked(strict, call, LEAD)
        sent = await _send(call, strict.lead, run)
        assert sent.status_code == 201, sent.text
        got = (await _run(strict, call, run))["run"]
    activity = sent.json()["activity"]
    assert activity["in_reply_to"] == q
    assert activity["content"]["answered_as"] == "addressee"
    assert activity["content"]["rule_bound"] is True
    assert activity["steers"] is True
    stored = _row(strict, activity["id"])
    assert stored["answered_as"] == "addressee" and stored["rule_bound"] is True
    assert "on_behalf_of" not in stored and "stand_in_id" not in stored
    answer = got["answer"]
    assert answer is not None and answer["id"] == activity["id"], answer
    assert (answer["by"], answer["answered_as"], answer["on_behalf_of"], answer["steers"]) == (
        LEAD, "addressee", None, True)
    assert got["status"] == "in_progress"


@_DB_GATE
async def test_rule_the_member_gets_403_and_the_run_stays_awaiting(strict) -> None:
    """Row 4. The run's member is not the addressee: 403, and nothing moves."""
    async with _session(strict.p) as call:
        run, _q = await _asked(strict, call, LEAD)
        sent = await _send(call, strict.member, run)
        status, state = await _status(call, strict.agent, run)
        reads = await call(strict.member, "GET", f"/projects/agent-runs/{run}")
    _refused_as_addressee_only(sent)
    assert (status, state) == ("awaiting", "awaiting")
    assert _prompts(strict, run) == 0
    # `may_answer_run` reads `answer_right`, so the read agrees with the route.
    assert reads.json()["run"]["can_answer"] is False


@_DB_GATE
async def test_rule_the_creator_and_an_assignee_get_403(strict) -> None:
    """Row 5. The creator and an assignee who are not named get 403."""
    async with _session(strict.p) as call:
        run, _q = await _asked(strict, call, LEAD)
        by_creator = await _send(call, strict.creator, run)
        with _assignee(strict, OUTSIDER):
            by_assignee = await _send(call, strict.outsider, run)
        status, _state = await _status(call, strict.agent, run)
    _refused_as_addressee_only(by_creator)
    _refused_as_addressee_only(by_assignee)
    assert status == "awaiting" and _prompts(strict, run) == 0


@_DB_GATE
async def test_rule_an_unnamed_admin_gets_403(strict) -> None:
    """Row 6. An admin who is not named, with no stand-in record, gets 403."""
    async with _session(strict.p) as call:
        run, _q = await _asked(strict, call, LEAD)
        sent = await _send(call, strict.named_admin, run)
        status, _state = await _status(call, strict.agent, run)
    _refused_as_addressee_only(sent)
    assert status == "awaiting" and _prompts(strict, run) == 0


@_DB_GATE
async def test_rule_another_member_gets_403(strict) -> None:
    """Row 7. A member who sees the task, in no group, gets the new 403."""
    async with _session(strict.p) as call:
        run, _q = await _asked(strict, call, LEAD)
        sent = await _send(call, strict.watcher, run)
    _refused_as_addressee_only(sent)


@_DB_GATE
async def test_rule_a_member_who_cannot_see_gets_404(strict) -> None:
    """Row 8. A member who cannot open the task gets 404, as today. The hidden
    task asks its own member, so rule 1 holds on it too."""
    async with _session(strict.p) as call:
        run, _q = await _asked(strict, call, MEMBER, task=strict.task_hidden)
        sent = await _send(call, strict.outsider, run)
        mine = await _send(call, strict.member, run)
    assert sent.status_code == 404, sent.text
    assert mine.status_code == 201, mine.text


@_DB_GATE
async def test_rule_the_addressee_who_is_the_member_answers(strict) -> None:
    """Rule 1. ``for`` names the run's member: the member answers as the
    addressee."""
    async with _session(strict.p) as call:
        run, _q = await _asked(strict, call, MEMBER)
        sent = await _send(call, strict.member, run)
    assert sent.status_code == 201, sent.text
    assert sent.json()["activity"]["content"]["answered_as"] == "addressee"
    assert sent.json()["activity"]["steers"] is True


@_DB_GATE
async def test_rule_a_question_with_no_for_is_as_on_main(strict) -> None:
    """The right column of the table. With no ``for``, the member and an admin
    answer, a watcher gets the old 403, and ``steers`` is null."""
    async with _session(strict.p) as call:
        run, _q = await _asked(strict, call, None)
        refused = await _send(call, strict.watcher, run)
        mine = await _send(call, strict.member, run)
        got = (await _run(strict, call, run))["run"]["answer"]
        _clear_runs(strict)
        run2, _q2 = await _asked(strict, call, None)
        by_admin = await _send(call, strict.named_admin, run2)
    assert refused.status_code == 403, refused.text
    assert refused.json()["detail"] == ANSWER_REFUSED.format(name=MEMBER)
    assert mine.status_code == 201, mine.text
    content = mine.json()["activity"]["content"]
    assert (content["answered_as"], content["rule_bound"]) == ("member", False)
    assert mine.json()["activity"]["steers"] is None
    assert got is not None and got["id"] == mine.json()["activity"]["id"]
    assert (got["answered_as"], got["steers"]) == ("member", None)
    assert by_admin.status_code == 201, by_admin.text
    assert by_admin.json()["activity"]["content"]["answered_as"] == "role"


@_DB_GATE
async def test_rule_the_outside_decision_on_an_addressed_question_is_409(
        strict, monkeypatch) -> None:
    """Rule 6. The agent cannot close a question that names another person.
    A question for the run's member, and the flag off, stay as today."""
    body = {"decision": "Approve", "where": "Claude Code chat", "selected": ["pg"]}
    async with _session(strict.p) as call:
        run, _q = await _asked(strict, call, LEAD)
        refused = await call(strict.agent, "POST", f"/projects/agent-runs/{run}/outside-decision",
                             {**body, "idempotency_key": _key()})
        status, _state = await _status(call, strict.agent, run)
        own, _q2 = await _asked(strict, call, MEMBER, task=strict.task_hidden)
        taken = await call(strict.agent, "POST", f"/projects/agent-runs/{own}/outside-decision",
                           {**body, "idempotency_key": _key()})
        _flag(monkeypatch, False)
        loose_taken = await call(strict.agent, "POST",
                                 f"/projects/agent-runs/{run}/outside-decision",
                                 {**body, "idempotency_key": _key()})
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["error"] == agent_runs.OUTSIDE_ADDRESSED
    assert status == "awaiting"
    assert taken.status_code == 201, taken.text
    assert loose_taken.status_code == 201, loose_taken.text


@_DB_GATE
async def test_rule_a_replace_by_a_person_who_lost_the_right_gets_403(
        loose, monkeypatch) -> None:
    """Rule 7. With the flag off the member answers the addressed question.
    The flag goes on, and the member's replace writes a new answer, so the
    rule runs again under the lock: 403, and the old answer stays."""
    w = loose
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        mine = await _send(call, w.member, run)
        assert mine.status_code == 201, mine.text
        old = mine.json()["activity"]["id"]
        _flag(monkeypatch, True)
        sent = await call(w.member, "POST", f"/projects/agent-runs/{run}/answer/replace",
                          {"answer_id": old, "selected": ["my"], "idempotency_key": _key()})
    _refused_as_addressee_only(sent)
    stored = _row(w, old)
    assert "withdrawn" not in stored and stored["answered_as"] == "member"
    assert _prompts(w, run) == 1


@_DB_GATE
async def test_a_flag_off_answer_stays_live_after_the_flip(loose, monkeypatch) -> None:
    """Items 4 and 8 (review P3-a). The stamp decides, not the flag of today.
    The member answers the addressed question with the flag off, so the row
    holds ``rule_bound`` false. After the flip the answer is still the run's
    answer, ``steers`` stays null, and the member is still its taker (SW-43)."""
    w = loose
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        mine = await _send(call, w.member, run)
        assert mine.status_code == 201, mine.text
        old = mine.json()["activity"]["id"]
        _flag(monkeypatch, True)
        got = (await call(w.member, "GET", f"/projects/agent-runs/{run}")).json()["run"]["answer"]
        withdraw = await call(w.member, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                              {"answer_id": old, "idempotency_key": _key()})
    assert _row(w, old)["rule_bound"] is False
    assert got is not None and got["id"] == old, got
    assert (got["steers"], got["changeable"]) == (None, True)
    assert withdraw.status_code == 200, withdraw.text


@_DB_GATE
async def test_rule_the_member_start_on_an_addressed_question_gets_403(strict) -> None:
    """Review P1. The member's start with a body on the open run writes a
    prompt through the shared write. It answers the addressed question, so the
    rule binds there too: 403, the run stays ``awaiting``, and no prompt row."""
    w = strict
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        sent = await call(w.member, "POST", f"/projects/tasks/{w.task}/agent-runs",
                          {"connection_id": w.conn, "body": "Merge it now"})
        status, state = await _status(call, w.agent, run)
        theirs = await _send(call, w.lead, run)
    _refused_as_addressee_only(sent)
    assert (status, state) == ("awaiting", "awaiting")
    # Only the addressee's answer is a prompt row: the start wrote nothing.
    assert theirs.status_code == 201, theirs.text
    assert _prompts(w, run) == 1


async def _waiting_rows(w: Any, call: Any, run: str) -> list[dict[str, Any]]:
    body = {"project_id": w.proj["id"], "config": {
        "sections": ["waiting"], "weeks": 12, "skip_current_week": False}}
    got = await call(w.named_admin, "POST", "/projects/reports/preview", body)
    assert got.status_code == 200, got.text
    return [r for r in got.json()["sections"]["waiting"]["questions"] if r["run_id"] == run]


@_DB_GATE
async def test_analytics_waiting_names_the_addressee_with_the_flag_on(
        on, monkeypatch) -> None:
    """FM 7 (review G3). With the flag on, a question row of analytics
    waiting names the addressee as ``person``, as the roll-up does. A question
    with no ``for`` names the run's member. With the flag off the key is
    absent, as on ``main``."""
    async with _session(on.p) as call:
        run, _q = await _asked(on, call, LEAD)
        _flag(monkeypatch, False)
        off = await _waiting_rows(on, call, run)
        _flag(monkeypatch, True)
        addressed = await _waiting_rows(on, call, run)
        _clear_runs(on)
        plain, _q2 = await _asked(on, call, None)
        unaddressed = await _waiting_rows(on, call, plain)
    assert len(off) == 1 and "person" not in off[0], off
    assert len(addressed) == 1 and addressed[0]["person"] == LEAD, addressed
    assert addressed[0]["member"] == MEMBER
    assert len(unaddressed) == 1 and unaddressed[0]["person"] == MEMBER, unaddressed


@_DB_GATE
async def test_rule_the_addressee_takes_back_own_answer(strict) -> None:
    """Rule 7. The addressee wrote the answer, so the addressee may replace it
    and withdraw it. The run's member has no such right on it."""
    w = strict
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        first = (await _send(call, w.lead, run)).json()["activity"]["id"]
        got = (await call(w.lead, "GET", f"/projects/agent-runs/{run}")).json()
        by_member = await call(w.member, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                               {"answer_id": first, "idempotency_key": _key()})
        replaced = await call(w.lead, "POST", f"/projects/agent-runs/{run}/answer/replace",
                              {"answer_id": first, "selected": ["my"],
                               "idempotency_key": _key()})
        assert replaced.status_code == 200, replaced.text
        second = replaced.json()["activity"]["id"]
        withdrawn = await call(w.lead, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                               {"answer_id": second, "idempotency_key": _key()})
        status, _state = await _status(call, w.agent, run)
    assert got["run"]["answer"]["changeable"] is True
    _refused_as_addressee_only(by_member)
    assert replaced.json()["activity"]["content"]["answered_as"] == "addressee"
    assert replaced.json()["activity"]["steers"] is True
    assert withdrawn.status_code == 200, withdrawn.text
    assert status == "awaiting"


@_DB_GATE
async def test_a_flag_off_answer_keeps_steers_null(loose, monkeypatch) -> None:
    """Item 8. The addressee answers with the flag off. After the flag goes
    on, ``steers`` of that answer stays null: it reads the stamp, not the flag."""
    w = loose
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        sent = await _send(call, w.lead, run)
        assert sent.status_code == 201, sent.text
        before = (await _run(w, call, run))["run"]["answer"]
        _flag(monkeypatch, True)
        after = await _run(w, call, run)
    mine = sent.json()["activity"]
    assert mine["content"]["rule_bound"] is False and mine["steers"] is None
    assert before["steers"] is None
    assert after["run"]["answer"]["id"] == mine["id"]
    assert after["run"]["answer"]["steers"] is None
    [read] = [a for a in after["activities"] if a["id"] == mine["id"]]
    assert read["steers"] is None


@_DB_GATE
async def test_a_body_with_a_stamp_key_changes_no_stamp(strict) -> None:
    """Item 2. A body that holds a stamp key is refused before any write, and
    the stamp of a clean answer is the server's own."""
    w = strict
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        refused = []
        for key, value in (("answered_as", "addressee"), ("on_behalf_of", LEAD),
                           ("stand_in_id", "00000000-0000-0000-0000-000000000001")):
            refused.append(await _send(call, w.member, run, **{key: value}))
        assert _prompts(w, run) == 0
        mine = await _send(call, w.lead, run)
    for sent in refused:
        assert sent.status_code == 422, sent.text
    assert mine.status_code == 201, mine.text
    stored = _row(w, mine.json()["activity"]["id"])
    assert stored["answered_as"] == "addressee"
    assert "on_behalf_of" not in stored and "stand_in_id" not in stored


@_DB_GATE
async def test_with_the_addressee_flag_off_each_case_is_as_on_main(loose) -> None:
    """With the flag off: the member, an admin and the creator answer an
    addressed question, a watcher gets the old 403 text, the agent records an
    outside decision, and ``steers`` is null on each answer."""
    w = loose
    assert not filters.answer_addressee_only(w.org)
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        refused = await _send(call, w.watcher, run)
        mine = await _send(call, w.member, run)
        # A person's read: the agent's own read would close the window.
        got = (await call(w.member, "GET", f"/projects/agent-runs/{run}")).json()["run"]["answer"]
        answers = {}
        for name, user in (("role", w.named_admin), ("creator", w.creator)):
            _clear_runs(w)
            other, _q2 = await _asked(w, call, LEAD)
            answers[name] = await _send(call, user, other)
        _clear_runs(w)
        last, _q3 = await _asked(w, call, LEAD)
        outside = await call(w.agent, "POST", f"/projects/agent-runs/{last}/outside-decision",
                             {"decision": "Approve", "where": "Claude Code chat",
                              "idempotency_key": _key()})
    assert refused.status_code == 403, refused.text
    assert refused.json()["detail"] == ANSWER_REFUSED_FOR.format(named=LEAD, name=MEMBER)
    assert mine.status_code == 201, mine.text
    assert mine.json()["activity"]["content"]["answered_as"] == "member"
    assert mine.json()["activity"]["steers"] is None
    # SW-120: the member's answer is the run's answer, and nothing steers.
    assert got is not None and got["id"] == mine.json()["activity"]["id"]
    assert (got["answered_as"], got["steers"], got["changeable"]) == ("member", None, True)
    for name, sent in answers.items():
        assert sent.status_code == 201, (name, sent.text)
        assert sent.json()["activity"]["content"]["answered_as"] == name
        assert sent.json()["activity"]["steers"] is None
    assert outside.status_code == 201, outside.text


@_DB_GATE
@pytest.mark.parametrize("flag_on", [False, True], ids=["flag_off", "flag_on"])
async def test_for_me_and_the_bell_follow_the_rule_in_both_states(
        on, monkeypatch, flag_on: bool) -> None:
    """SW-121e (Q24d). With the flag off, For me and the bell read as on
    ``main``: the member and the addressee each get the row and the bell.
    With the flag on, only the addressee gets them on an addressed question.
    The unnamed admin gets neither in both states."""
    _flag(monkeypatch, flag_on)
    async with _session(on.p) as call:
        run, _q = await _asked(on, call, LEAD)
        for_member = [r["run_id"] for r in await _mine(call, on.member)]
        for_lead = [r["run_id"] for r in await _mine(call, on.lead)]
        for_admin = [r["run_id"] for r in await _mine(call, on.named_admin)]
    assert run in for_lead and run not in for_admin
    assert (run in for_member) is not flag_on
    bells = _bells(on)
    assert LEAD in bells and on.named_admin.email not in bells
    assert (MEMBER in bells) is not flag_on


# ═══════════════════════════════════════════════════════════════════════════
# SW-121f (task 5042): a second named person (also_for)
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
async def test_rule_both_named_people_answer_with_the_stamp(strict) -> None:
    """M26. The question names :data:`LEAD` in ``for`` and :data:`SECOND` (a
    watcher with no role) in ``also_for``. Each answers with 201, the stamp
    ``addressee`` and ``steers`` true, and the answer is the run's answer."""
    w = strict
    watch(w, SECOND)
    got: dict[str, Any] = {}
    async with _session(w.p) as call:
        for name, user in (("for", w.lead), ("also_for", w.second)):
            _clear_runs(w)
            run, q = await _asked(w, call, LEAD, also=SECOND)
            sent = await _send(call, user, run)
            assert sent.status_code == 201, (name, sent.text)
            # Read the row before the next step clears the run.
            stored = _row(w, sent.json()["activity"]["id"])
            got[name] = (q, sent, (await _run(w, call, run))["run"], stored)
    for name, who in (("for", LEAD), ("also_for", SECOND)):
        q, sent, the_run, stored = got[name]
        activity = sent.json()["activity"]
        assert activity["in_reply_to"] == q
        assert activity["content"]["answered_as"] == "addressee", name
        assert activity["content"]["rule_bound"] is True
        assert activity["steers"] is True
        assert stored["answered_as"] == "addressee" and stored["rule_bound"] is True
        assert "on_behalf_of" not in stored and "stand_in_id" not in stored
        answer = the_run["answer"]
        assert answer is not None and answer["id"] == activity["id"], (name, answer)
        assert (answer["by"], answer["answered_as"], answer["steers"]) == (
            who, "addressee", True)


@_DB_GATE
async def test_rule_others_still_get_403_with_also_for(strict) -> None:
    """An assignee who is not named, the run's member and an unnamed admin
    still get the 403 of the rule table."""
    w = strict
    watch(w, SECOND)
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD, also=SECOND)
        with _assignee(w, OUTSIDER):
            by_assignee = await _send(call, w.outsider, run)
        by_member = await _send(call, w.member, run)
        by_admin = await _send(call, w.named_admin, run)
        status, _state = await _status(call, w.agent, run)
    for sent in (by_assignee, by_member, by_admin):
        _refused_as_addressee_only(sent)
    assert status == "awaiting" and _prompts(w, run) == 0


@_DB_GATE
@pytest.mark.parametrize("flag_on", [False, True], ids=["flag_off", "flag_on"])
async def test_for_me_lists_both_named_people(on, monkeypatch, flag_on: bool) -> None:
    """For me lists the question for both named people, with ``why``
    ``asked_you``, in both states of the flag."""
    _flag(monkeypatch, flag_on)
    watch(on, SECOND)
    async with _session(on.p) as call:
        run, _q = await _asked(on, call, LEAD, also=SECOND)
        rows = {who.email: await _mine(call, who) for who in (on.lead, on.second)}
    for email, mine in rows.items():
        assert [(r["run_id"], r["why"]) for r in mine] == [(run, "asked_you")], email


@_DB_GATE
async def test_with_the_flag_off_also_for_is_as_on_main(loose) -> None:
    """M27. The dark rule of SW-121f. With the flag off, ``also_for`` gives no
    right: the second person (a watcher, in no group of D-EA-14) gets the old
    403, and the member still answers as ``member`` with ``steers`` null."""
    w = loose
    watch(w, SECOND)
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD, also=SECOND)
        refused = await _send(call, w.second, run)
        mine = await _send(call, w.member, run)
    assert refused.status_code == 403, refused.text
    assert refused.json()["detail"] == ANSWER_REFUSED_FOR.format(named=LEAD, name=MEMBER)
    assert mine.status_code == 201, mine.text
    assert mine.json()["activity"]["content"]["answered_as"] == "member"
    assert mine.json()["activity"]["steers"] is None


# ═══════════════════════════════════════════════════════════════════════════
# SW-121e2 (task 5834): the gone addressee
# ═══════════════════════════════════════════════════════════════════════════
#
# Spec §5.13.8, "The gone addressee". With ``AGENT_ANSWER_ADDRESSEE_ORGS`` on,
# the run of a question that nobody can answer reads ``needs_agent``
# ``addressee_gone``, and its open question carries ``addressee_gone``. The
# mutations, each red in the named test:
#
# * M-e2-a. ``R`` ``_NEEDS_AGENT_REASON_SQL`` drops ``AND :addr_gone_on``.
#   ``test_gone_with_the_flag_off_needs_agent_is_as_on_main``.
# * M-e2-b. ``R`` ``addressee_gone_sql`` drops the ``also_for`` arm.
#   ``test_gone_a_live_also_for_person_keeps_it_not_gone``.
# * M-e2-c. ``R`` ``_runs_out`` drops the key. ``test_gone_an_addressee_with_no_active_user``.
# * M-e2-d. ``R`` ``_read_run`` drops ``_gone_on_single_read``.
#   ``test_gone_on_the_single_read_an_addressee_who_lost_the_grant``.
# * M-e2-e. ``R`` ``_gone_on_single_read`` drops the stand-in arm.
#   ``test_gone_on_the_single_read_a_stand_in_who_can_open_keeps_it``.
# * M-e2-g. ``R`` ``_live_stand_in_sql`` adds a test that the giver is active.
#   ``test_gone_a_departed_giver_with_a_live_stand_in_is_not_gone``.
#
# The owner answered yes on task 5834 (answer 02fbe6b3, 2026-12-10): a
# stand-in who passes the four tests still answers for a giver who left.
#
# A run takes one open question (``_MOVES``). So the agent asks again on a NEW
# run: it finishes the gone run, and ``ask_on_task`` starts a new run
# (orchestrator, 2026-12-10). The two ``read`` cases write a row as the owner of
# the table, and prove only the order of the read.

GONE = agent_runs.ADDRESSEE_GONE_KEY


@contextmanager
def _suspended(w: Any, *emails: str):
    """Each of *emails* has no active ``app_user`` for the block. The world
    is of the module, so the block puts each status back."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET status = 'suspended'"
                       " WHERE lower(email) = ANY(:e)"), {"e": [e.lower() for e in emails]})
    try:
        yield
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_user SET status = 'active'"
                           " WHERE lower(email) = ANY(:e)"), {"e": [e.lower() for e in emails]})


@contextmanager
def _hidden_grant(w: Any, *emails: str):
    """Each of *emails* opens the hidden task through a grant, for the block."""
    ids: list[str] = []
    with w.p.admin_engine.begin() as c:
        for email in emails:
            ids.append(str(c.execute(text(
                "INSERT INTO pm_project_grants (organization_id, project_id, subject, created_by)"
                " VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :s, :e) RETURNING id"),
                {"o": w.org, "p": w.hidden["id"], "s": email, "e": CREATOR}).scalar()))
    try:
        yield dict(zip(emails, ids, strict=True))
    finally:
        _drop_grants(w, ids)


def _drop_grants(w: Any, ids: list[str]) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_project_grants WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": ids})


def _stand_in(w: Any, giver: str, stand_in: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_answer_stand_ins"))
        c.execute(text(
            "INSERT INTO pm_answer_stand_ins (organization_id, giver, stand_in, created_via)"
            " VALUES (CAST(:o AS uuid), :g, :s, 'settings')"),
            {"o": w.org, "g": giver, "s": stand_in})


def _question_row(w: Any, run: str, named: str) -> str:
    """A newer open question of *run* that names *named*, written as the owner
    of the table. A READ test only: the route refuses a second question on an
    ``awaiting`` run (``_MOVES``), and the agent asks on a new run instead."""
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, type,"
            " content, actor, actor_via)"
            " SELECT r.organization_id, r.id, r.task_id, 'elicitation',"
            " jsonb_build_object('body', 'Who else?', 'for', CAST(:n AS text)),"
            " r.member_email, r.client_via FROM pm_agent_runs r WHERE r.id = CAST(:r AS uuid)"
            " RETURNING id"), {"r": run, "n": named}).scalar())


def _taken_row(w: Any, run: str, question: str, by: str) -> None:
    """An ``addressed`` row of *by* on *question*, as the take writes it. A
    READ test only: the route refuses a take of a question that names a
    person (409 ``TAKE_HAS_DECIDER``)."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, type,"
            " content, actor)"
            " SELECT r.organization_id, r.id, r.task_id, 'addressed',"
            " jsonb_build_object('body', 'Taken', 'for', CAST(:b AS text),"
            "                    'question', CAST(:q AS text)),"
            " CAST(:b AS text) FROM pm_agent_runs r WHERE r.id = CAST(:r AS uuid)"),
            {"r": run, "q": question, "b": by})


async def _gone_listed(w: Any, call: Any, run: str) -> dict[str, Any] | None:
    """The row of *run* in the ``needs_agent=true`` list, as ``my_work`` reads
    it, or None."""
    got = await call(w.agent, "GET", "/projects/agent-runs?needs_agent=true")
    assert got.status_code == 200, got.text
    rows = [r for r in got.json()["rows"] if r["id"] == run]
    return rows[0] if rows else None


def _gone_of(body: dict[str, Any]) -> tuple[Any, Any]:
    """``(needs_agent, open_elicitation.addressee_gone)`` of a run wire."""
    question = body.get("open_elicitation") or {}
    return body.get("needs_agent"), question.get(GONE, "absent")


@pytest.fixture
def gone(strict, monkeypatch):
    """The flag on, and AGENT_ANSWER_STAND_INS_ORGS on too, with no record."""
    monkeypatch.setattr(get_settings(), "agent_answer_stand_ins_orgs", "*")
    with strict.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_answer_stand_ins"))
    return strict


@_DB_GATE
async def test_gone_an_addressee_with_no_active_user(gone) -> None:
    """Done when, item 1 and 2. The addressee has no active ``app_user``. The
    single read, the list and the needs_agent list all say gone, and the edge
    gives ``my_work`` the reason ``run_addressee_gone``."""
    w = gone
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        before = (await _run(w, call, run))["run"]
        with _suspended(w, LEAD):
            single = (await _run(w, call, run))["run"]
            listed = await _listed(w, call, run)
            needs = await _gone_listed(w, call, run)
    assert before["status"] == "awaiting"
    assert _gone_of(before) == (None, False)
    assert _gone_of(single) == ("addressee_gone", True)
    assert _gone_of(listed) == ("addressee_gone", True)
    assert needs is not None and _gone_of(needs) == ("addressee_gone", True)
    reason = edge_tools._waiting_reason(needs)
    assert edge_tools.WAITING_REASONS[reason] == "run_addressee_gone"
    projected = edge_tools.agent_run(single)
    assert projected["needs_agent"] == "addressee_gone"
    assert projected["open_question"][GONE] is True


@_DB_GATE
async def test_gone_the_agent_finishes_and_asks_on_a_new_run(gone) -> None:
    """Done when, item 3, through the routes that the edge calls. The agent
    finishes the gone run (``finish_agent_run``): it is ``completed``, and it
    leaves ``needs_agent`` and ``my_work``. ``ask_on_task`` then starts a new
    run on the task, and its question for an active person is not gone."""
    w = gone
    async with _session(w.p) as call:
        old, _q = await _asked(w, call, LEAD)
        with _suspended(w, LEAD):
            first = (await _run(w, call, old))["run"]
            done = await call(w.agent, "POST", f"/projects/agent-runs/{old}/finish",
                              {"summary": "Lead left. I ask the admin.",
                               "idempotency_key": _key()})
            assert done.status_code == 200, done.text
            ended = (await _run(w, call, old))["run"]
            old_needs = await _gone_listed(w, call, old)
            new, _q2 = await _asked(w, call, NAMED_ADMIN)
            fresh = (await _run(w, call, new))["run"]
            new_needs = await _gone_listed(w, call, new)
    assert _gone_of(first) == ("addressee_gone", True)
    assert ended["status"] == "completed"
    assert ended["needs_agent"] is None and ended["open_elicitation"] is None
    assert old_needs is None
    assert new != old and fresh["status"] == "awaiting"
    assert _gone_of(fresh) == (None, False) and new_needs is None


@_DB_GATE
async def test_gone_read_a_newer_question_row_is_the_one_the_rule_reads(gone) -> None:
    """A READ test. A newer open question that names an active person is the
    one that the rule reads, so the run leaves ``needs_agent``. The test
    writes the row, because a route never writes it (``_MOVES``)."""
    w = gone
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        with _suspended(w, LEAD):
            first = (await _run(w, call, run))["run"]
            newer = _question_row(w, run, NAMED_ADMIN)
            after = (await _run(w, call, run))["run"]
            needs = await _gone_listed(w, call, run)
    assert _gone_of(first) == ("addressee_gone", True)
    assert after["open_elicitation"]["id"] == newer
    assert _gone_of(after) == (None, False)
    assert needs is None


@_DB_GATE
async def test_gone_read_order_the_newest_take_names_the_addressee(gone) -> None:
    """A READ-ORDER test. ``addressee_sql`` reads the newest ``addressed`` row
    first. A question with no ``for`` is never gone. A take by the route names
    an active person, so the question stays not gone, and it goes gone when
    that person leaves. The route refuses a take of a named question (409
    ``TAKE_HAS_DECIDER``), so the last step writes the row. The order matters
    only if a later slice allows such a take."""
    w = gone
    async with _session(w.p) as call:
        run, q = await _asked(w, call, None)
        with _suspended(w, LEAD):
            no_for = (await _run(w, call, run))["run"]
        took = await call(w.lead, "POST", f"/projects/agent-runs/{run}/questions/{q}/take")
        assert took.status_code == 201, took.text
        taken = (await _run(w, call, run))["run"]
        with _suspended(w, LEAD):
            left = (await _run(w, call, run))["run"]
            _taken_row(w, run, q, NAMED_ADMIN)
            again = (await _run(w, call, run))["run"]
    assert _gone_of(no_for) == (None, False)
    assert _gone_of(taken) == (None, False)
    assert _gone_of(left) == ("addressee_gone", True)
    assert _gone_of(again) == (None, False)


@_DB_GATE
async def test_gone_a_live_also_for_person_keeps_it_not_gone(gone) -> None:
    """Done when, item 5 (Q24g, D249). The question is gone only when the
    addressee and the person in ``also_for`` are both gone."""
    w = gone
    watch(w, SECOND)
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD, also=SECOND)
        with _suspended(w, LEAD):
            one = (await _run(w, call, run))["run"]
            one_listed = await _gone_listed(w, call, run)
        with _suspended(w, LEAD, SECOND):
            both = (await _run(w, call, run))["run"]
    assert _gone_of(one) == (None, False) and one_listed is None
    assert _gone_of(both) == ("addressee_gone", True)


@_DB_GATE
async def test_gone_on_the_single_read_an_addressee_who_lost_the_grant(gone) -> None:
    """Done when, item 7. An ACTIVE addressee who cannot open the task reads
    gone on the single read only. The list does not run the visibility test,
    by design (spec, "The two reads can differ")."""
    w = gone
    async with _session(w.p) as call:
        with _hidden_grant(w, NAMED_ADMIN) as grants:
            run, _q = await _asked(w, call, NAMED_ADMIN, task=w.task_hidden)
            sees = (await _run(w, call, run))["run"]
            _drop_grants(w, list(grants.values()))
            single = (await _run(w, call, run))["run"]
            listed = await _listed(w, call, run)
            needs = await _gone_listed(w, call, run)
    assert _gone_of(sees) == (None, False)
    assert _gone_of(single) == ("addressee_gone", True)
    assert _gone_of(listed) == (None, False) and needs is None


@_DB_GATE
async def test_gone_on_the_single_read_a_stand_in_who_can_open_keeps_it(gone) -> None:
    """Done when, item 6. An ACTIVE giver who lost the grant has a stand-in who
    passes the four tests, so the question is not gone. When the stand-in
    also cannot open the task, it is gone."""
    w = gone
    _stand_in(w, NAMED_ADMIN, BLIND_ADMIN)
    try:
        async with _session(w.p) as call:
            with _hidden_grant(w, NAMED_ADMIN, BLIND_ADMIN) as grants:
                run, _q = await _asked(w, call, NAMED_ADMIN, task=w.task_hidden)
                _drop_grants(w, [grants[NAMED_ADMIN]])
                kept = (await _run(w, call, run))["run"]
                _drop_grants(w, [grants[BLIND_ADMIN]])
                lost = (await _run(w, call, run))["run"]
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_answer_stand_ins"))
    assert _gone_of(kept) == (None, False)
    assert _gone_of(lost) == ("addressee_gone", True)


@_DB_GATE
async def test_gone_with_the_flag_off_needs_agent_is_as_on_main(loose) -> None:
    """Done when, the flag off. ``needs_agent`` keeps its value of ``main``,
    and the open question has no key, on the single read, the list and the
    needs_agent list. Mutation M-e2-a turns it red."""
    w = loose
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        with _suspended(w, LEAD):
            single = (await _run(w, call, run))["run"]
            listed = await _listed(w, call, run)
            needs = await _gone_listed(w, call, run)
        with _hidden_grant(w, NAMED_ADMIN) as grants:
            _clear_runs(w)
            hidden, _q2 = await _asked(w, call, NAMED_ADMIN, task=w.task_hidden)
            _drop_grants(w, list(grants.values()))
            lost = (await _run(w, call, hidden))["run"]
    for body in (single, listed, lost):
        assert body["needs_agent"] is None, body["needs_agent"]
        assert GONE not in body["open_elicitation"], body["open_elicitation"]
    assert needs is None
    assert GONE not in edge_tools.agent_run(single)["open_question"]


@_DB_GATE
async def test_gone_a_departed_giver_with_a_live_stand_in_is_not_gone(gone) -> None:
    """Done when, item 6 (the owner answered yes on task 5834, answer
    02fbe6b3). The giver has no active ``app_user``. A stand-in who passes the
    four tests keeps the question not gone, on the list and on the single
    read. With no record, the same question is gone."""
    w = gone
    _stand_in(w, LEAD, NAMED_ADMIN)
    try:
        async with _session(w.p) as call:
            run, _q = await _asked(w, call, LEAD)
            with _suspended(w, LEAD):
                single = (await _run(w, call, run))["run"]
                listed = await _listed(w, call, run)
                needs = await _gone_listed(w, call, run)
                with w.p.admin_engine.begin() as c:
                    c.execute(text("DELETE FROM pm_answer_stand_ins"))
                alone = (await _run(w, call, run))["run"]
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_answer_stand_ins"))
    assert _gone_of(single) == (None, False)
    assert _gone_of(listed) == (None, False) and needs is None
    assert _gone_of(alone) == ("addressee_gone", True)


@contextmanager
def _moved(w: Any, email: str, org: str):
    """*email* is an ACTIVE ``app_user`` of *org* for the block, and no longer
    one of the world's org."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET organization_id = CAST(:o AS uuid), status = 'active'"
                       " WHERE lower(email) = :e AND organization_id = CAST(:w AS uuid)"),
                  {"o": org, "e": email.lower(), "w": w.org})
    try:
        yield
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_user SET organization_id = CAST(:w AS uuid)"
                           " WHERE lower(email) = :e AND organization_id = CAST(:o AS uuid)"),
                      {"o": org, "e": email.lower(), "w": w.org})


@_DB_GATE
async def test_gone_an_addressee_active_in_another_org_is_gone(gone) -> None:
    """V3, the tenancy fence. An ``app_user`` that is active in ANOTHER org is
    no active member of this one, so the question is gone on the list and on
    the single read. Mutation: drop ``organization_id`` from
    ``_active_member_sql`` or ``_ACTIVE_PEOPLE_SQL``. FORCE RLS hides the row
    from the app role too, so the test also runs both texts as the owner of
    the tables, where only the org test of the text holds."""
    w = gone
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        with _moved(w, LEAD, w.org_b):
            single = (await _run(w, call, run))["run"]
            listed = await _listed(w, call, run)
            needs = await _gone_listed(w, call, run)
            # FORCE RLS already hides the other org's row from the app role.
            # So the texts run here as the owner of the tables, with the
            # tenant bound, and the org test of each text must hold alone.
            with w.p.admin_engine.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org})
                gone_ids = [str(r[0]) for r in c.execute(
                    text(agent_runs._gone_runs_sql()),
                    {"ids": [run], agent_runs.STAND_INS_BIND: True})]
                people = [r[0] for r in c.execute(
                    text(agent_runs._ACTIVE_PEOPLE_SQL), {"people": [LEAD]})]
    assert _gone_of(single) == ("addressee_gone", True)
    assert _gone_of(listed) == ("addressee_gone", True)
    assert needs is not None and needs["needs_agent"] == "addressee_gone"
    assert gone_ids == [run] and people == []


@_DB_GATE
async def test_gone_a_stronger_reason_keeps_its_place_on_the_single_read(gone) -> None:
    """V4. The single read writes ``addressee_gone`` only when the SQL gave no
    other reason. A route cannot make an ``in_progress`` run with an open
    question (a question moves its run to ``awaiting``). So the test sets the
    status and the strand as the owner of the table, as the sweep would see
    them. The addressee is active but lost the grant: the question reads
    gone, and ``needs_agent`` keeps ``stranded``. Mutation: the override
    writes when ``needs_agent`` is not None."""
    w = gone
    async with _session(w.p) as call:
        with _hidden_grant(w, NAMED_ADMIN) as grants:
            run, _q = await _asked(w, call, NAMED_ADMIN, task=w.task_hidden)
            _drop_grants(w, list(grants.values()))
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET status = 'in_progress'"
                               " WHERE id = CAST(:r AS uuid)"), {"r": run})
                c.execute(text(
                    "INSERT INTO pm_agent_run_strands"
                    " (organization_id, run_id, task_id, member_email, reason, seen_activity_at)"
                    " SELECT r.organization_id, r.id, r.task_id, r.member_email, 'agent_quiet',"
                    "        GREATEST(r.last_activity_at, r.last_signal_at)"
                    "   FROM pm_agent_runs r WHERE r.id = CAST(:r AS uuid)"), {"r": run})
            single = (await _run(w, call, run))["run"]
    assert single["status"] == "in_progress"
    assert _gone_of(single) == ("stranded", True)


@_DB_GATE
async def test_gone_a_poll_read_with_no_new_activity_still_reads_gone(gone) -> None:
    """R2. The single read runs once, on the read that ends the long poll.
    A poll after the cursor with no new activity ends by its deadline, so it
    still runs the test "can open the task". The route takes ``wait_s`` (the
    edge sends ``wait_seconds`` as ``wait_s``). Mutation R2a: ``_read_run``
    runs the test only when it found activities."""
    w = gone
    async with _session(w.p) as call:
        with _hidden_grant(w, NAMED_ADMIN) as grants:
            run, _q = await _asked(w, call, NAMED_ADMIN, task=w.task_hidden)
            _drop_grants(w, list(grants.values()))
            first = await _run(w, call, run)
            cursor = first["cursor"]
            polls = []
            for wait in (0, 1):
                got = await call(w.agent, "GET",
                                 f"/projects/agent-runs/{run}?after={cursor}&wait_s={wait}")
                assert got.status_code == 200, got.text
                polls.append(got.json())
    assert _gone_of(first["run"]) == ("addressee_gone", True)
    for body in polls:
        assert body["activities"] == [], body["activities"]
        assert _gone_of(body["run"]) == ("addressee_gone", True)


# ── SW-121e3 (task 6002): the gone question of the Questions list ─────────────
#
# ``GET /projects/agent-questions`` (``agent_questions.py``) gives each row
# ``addressee_gone`` with ``AGENT_ANSWER_ADDRESSEE_ORGS`` on for the bound org,
# by the ONE text of ``agent_runs._gone_runs_sql`` (``gone_run_ids``). With the
# flag off the key is absent, as the key of ``open_elicitation`` is. The mutations:
#
# * M-e3-a. ``Q`` ``question_rows`` drops ``addressee_gone``.
#   ``test_gone_list_an_addressee_with_no_active_user``.
# * M-e3-b. ``Q`` ``question_row`` sends the key with the flag off.
#   ``test_gone_list_with_the_flag_off_the_row_is_as_on_main``.
# * M-e3-c. ``R`` ``gone_run_ids`` reads the flag of another org, so a flag that
#   holds org B only gives org A a key.
#   ``test_gone_list_the_flag_of_another_org_adds_no_key``.
# * M-e3-e. ``R`` ``gone_run_ids`` reads the flag for no org, so a flag that holds
#   org A alone gives org A no key.
#   ``test_gone_list_the_flag_of_this_org_alone_gives_the_key``.
# * M-e3-d. ``R`` ``gone_run_ids`` drops the stand-in bind.
#   ``test_gone_list_a_departed_giver_with_a_live_stand_in_is_not_gone``.


async def _everyone_row(w: Any, call: Any, run: str) -> dict[str, Any]:
    """The row of *run* in "Everyone", as an admin reads it. An admin sees each
    question, so a removed addressee does not hide the row."""
    got = await call(w.named_admin, "GET", "/projects/agent-questions?scope=everyone")
    assert got.status_code == 200, got.text
    rows = [r for r in got.json()["rows"] if r["run_id"] == run]
    assert len(rows) == 1, got.json()["rows"]
    return rows[0]


@_DB_GATE
async def test_gone_list_an_addressee_with_no_active_user(gone) -> None:
    """Done when. A live addressee reads ``addressee_gone`` false. With no
    active ``app_user`` it reads true, and the list reads what the run read
    says. Mutation M-e3-a turns it red."""
    w = gone
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        before = await _everyone_row(w, call, run)
        with _suspended(w, LEAD):
            after = await _everyone_row(w, call, run)
            single = (await _run(w, call, run))["run"]
    assert before[GONE] is False
    assert after[GONE] is True
    assert _gone_of(single)[1] is after[GONE]


@_DB_GATE
async def test_gone_list_with_the_flag_off_the_row_is_as_on_main(loose, monkeypatch) -> None:
    """Done when, the flag off. The row has no ``addressee_gone`` key. With the
    flag on it has the key, and no other key moves. Mutation M-e3-b."""
    w = loose
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        with _suspended(w, LEAD):
            off = await _everyone_row(w, call, run)
            monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", "*")
            on_row = await _everyone_row(w, call, run)
    assert GONE not in off, off
    assert on_row[GONE] is True
    assert set(on_row) - {GONE} == set(off)


@_DB_GATE
async def test_gone_list_the_flag_of_another_org_adds_no_key(gone, monkeypatch) -> None:
    """R5. The flag holds org B only. The reader of org A, who sees a removed
    addressee, gets no key: the org comes from the session, not from ``*``.
    The reader of org A sees no row of org B. Mutation M-e3-c."""
    w = gone
    monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", w.org_b)
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        with _suspended(w, LEAD):
            row = await _everyone_row(w, call, run)
        with _suspended(w, LEAD):
            got = await call(_person(B_ADMIN, w.org_b, roles=("admin",)), "GET",
                             "/projects/agent-questions?scope=everyone")
    assert GONE not in row, row
    assert got.status_code == 200, got.text
    assert [r for r in got.json()["rows"] if r["run_id"] == run] == []


@_DB_GATE
async def test_gone_list_the_flag_of_this_org_alone_gives_the_key(gone, monkeypatch) -> None:
    """P3-1. The flag holds org A ALONE, not ``*``. Org A's gone row has the key
    true, and a live row has it false. Mutation M-e3-e (a read of the flag for
    no org) turns it red."""
    w = gone
    monkeypatch.setattr(get_settings(), "agent_answer_addressee_orgs", w.org)
    async with _session(w.p) as call:
        run, _q = await _asked(w, call, LEAD)
        live = await _everyone_row(w, call, run)
        with _suspended(w, LEAD):
            row = await _everyone_row(w, call, run)
    assert live[GONE] is False
    assert row[GONE] is True


@_DB_GATE
async def test_gone_list_a_departed_giver_with_a_live_stand_in_is_not_gone(gone) -> None:
    """Done when, the rule of task 5834. The giver has no active ``app_user``.
    A live stand-in keeps the question not gone in the list. With no record it
    is gone. Mutation M-e3-d."""
    w = gone
    _stand_in(w, LEAD, NAMED_ADMIN)
    try:
        async with _session(w.p) as call:
            run, _q = await _asked(w, call, LEAD)
            with _suspended(w, LEAD):
                kept = await _everyone_row(w, call, run)
                with w.p.admin_engine.begin() as c:
                    c.execute(text("DELETE FROM pm_answer_stand_ins"))
                alone = await _everyone_row(w, call, run)
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_answer_stand_ins"))
    assert kept[GONE] is False
    assert alone[GONE] is True
