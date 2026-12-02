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
* M5. ``R`` ``_activity_out``: no ``for``.
  ``test_a_read_shows_whom_a_question_is_for``.
* M6. ``E`` ``run_activity`` or ``_question``: no ``for``.
  ``test_a_read_shows_whom_a_question_is_for``.
* M7. ``R`` ``_activity_out``: ``for`` with the flag off.
  ``test_with_the_flag_off_the_wire_is_unchanged``.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")
pytest.importorskip("agent_edge", reason="agent edge not installed")

from acb_common import get_settings
from agent_edge import tools as edge_tools

from tests.unit.test_agent_ask_for_r8 import (  # noqa: F401 — fixtures
    LEAD,
    _ask_for,
    world,
)
from tests.unit.test_agent_ask_for_r8 import w as ask_for_w  # noqa: F401 — a fixture
from tests.unit.test_agent_runs_r8 import _act, _key, _select, _session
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
    an addressed question, null on one that is not."""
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

    # The gateway wire.
    assert asked_of(addressed)["for"] == LEAD
    assert addressed["run"]["open_elicitation"]["for"] == LEAD
    assert listed["open_elicitation"]["for"] == LEAD
    assert asked_of(unaddressed)["for"] is None
    assert unaddressed["run"]["open_elicitation"]["for"] is None
    # The edge, as get_agent_run and list_agent_runs give it to an agent.
    assert edge_tools.run_activity(asked_of(addressed))["for"] == LEAD
    assert edge_tools.agent_run(addressed["run"])["open_question"]["for"] == LEAD
    assert edge_tools.agent_run(listed)["open_question"]["for"] == LEAD
    assert edge_tools.run_activity(asked_of(unaddressed))["for"] is None
    assert edge_tools.agent_run(unaddressed["run"])["open_question"]["for"] is None
    # A line that is not a question carries no ``for`` key at all.
    others = [a for a in addressed["activities"] if a["type"] != "elicitation"]
    assert all("for" not in edge_tools.run_activity(a) for a in others)


@_DB_GATE
async def test_with_the_flag_off_the_wire_is_unchanged(ask_for_w) -> None:  # noqa: F811
    """Acceptance 4 (the SW-43 rule). With ``agent_answer_change_enabled``
    off, no read gains ``for`` or ``answer``."""
    w = ask_for_w
    assert not get_settings().agent_answer_change_enabled
    async with _session(w.p) as call:
        run, asked = await _ask_for(w, call, LEAD)
        assert asked.status_code == 201, asked.text
        assert "for" not in asked.json()["activity"]
        await _answer(call, w.lead, run, asked.json()["activity"]["id"])
        body = await _run(w, call, run)
        listed = await _listed(w, call, run)
    assert "answer" not in body["run"] and "answer" not in listed
    assert all("for" not in a for a in body["activities"])
    edge_run = edge_tools.agent_run(body["run"])
    assert "answer" not in edge_run
    assert all("for" not in edge_tools.run_activity(a) for a in body["activities"])
