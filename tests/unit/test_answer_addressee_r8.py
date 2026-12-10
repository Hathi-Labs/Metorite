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
    CREATOR,
    LEAD,
    MEMBER,
    OUTSIDER,
    SECOND,
    _ask_for,
    _bells,
    _mine,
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
