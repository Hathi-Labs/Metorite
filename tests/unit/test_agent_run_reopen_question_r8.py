"""WS-MCP SW-127 — a reopened run binds no question from before its finish (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §5.13, failure mode 14 and
slice SW-127. Metorite task 4828, FMEA task 4823.

The failure. An agent asks, and then finishes the run while the question is
open. A member prompt reopens the run. ``_answer`` set ``in_reply_to`` to the
newest open question, which was from before the finish. The old question took
an answer that its asker never sees.

The fix. ``agent_runs._newest_open_question`` leaves out a question from
before the end of a finished run, so the reopening prompt binds nothing.
``agent_runs._not_before_reopen_sql`` leaves out a question from before the
newest reopen (the ``reopens`` marker of RA-4b). ``_newest_open_question``
(the answer) and ``_OPEN_ELICITATIONS_SQL`` (the run wire) both read it. So the
reopening prompt binds no question, neither does a later prompt, and the wire
shows no open question, until the agent asks again.
A run that a task reopen puts back (``reopen_run_of_reopened_task``) writes no
marker, so its open question stays open.

This file runs on a REAL Postgres, through the real ``/projects`` router (R8)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_run_reopen_question_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``.

* Q1. ``G`` ``_newest_open_question``: drop the ``ended_at`` arm.
  ``test_the_reopening_prompt_binds_no_old_question``.
* Q2. ``G`` ``_not_before_reopen_sql``: return no arm.
  ``test_a_later_prompt_binds_no_old_question``.
* Q3. ``G`` ``_not_before_reopen_sql``: drop ``m.seq > q.seq``.
  ``test_a_new_question_after_the_reopen_takes_the_answer``.
* Q4. ``G`` ``_OPEN_ELICITATIONS_SQL``: do not read the one text.
  ``test_the_wire_shows_no_old_question_after_the_reopen``.
"""

from __future__ import annotations

import secrets
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _select, _session
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "sw127-alice@reopen.test"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org = promoted.org_a
    ns = SimpleNamespace(p=promoted, org=org)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice Reopen")
    ns.conn = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.agent = _agent(ALICE, org, ns.conn, R8_VIA)
    ns.person = _person(ALICE, org)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(170_000, 180_000))


def _key() -> str:
    return secrets.token_urlsafe(16)


async def _act(call: Any, user: Any, run: str, **body: Any) -> Any:
    body.setdefault("idempotency_key", _key())
    return await call(user, "POST", f"/projects/agent-runs/{run}/activities", body)


async def _asked_and_finished(w: Any, call: Any) -> tuple[Any, str, str]:
    """A run whose agent asked a ``select`` question and then finished while
    it was open. Returns the agent session, the run id and the question id."""
    task = _seed_task(w.p, w.org, ALICE, n=next(_numbers))
    agent = _in_session(w.agent, _key())
    claimed = await call(agent, "POST", f"/projects/tasks/{task}/claim", None)
    assert claimed.status_code == 200, claimed.text
    run_id = claimed.json()["agent_run_id"]
    asked = await _act(call, agent, run_id, **_select("Old question?"))
    assert asked.status_code == 201, asked.text
    assert asked.json()["run"]["status"] == "awaiting"
    done = await call(agent, "POST", f"/projects/agent-runs/{run_id}/finish",
                      {"summary": "Done", "idempotency_key": _key()})
    assert done.status_code == 200, done.text
    assert done.json()["run"]["status"] == "completed"
    return agent, run_id, asked.json()["activity"]["id"]


@_DB_GATE
class TestAReopenedRun:

    async def test_the_reopening_prompt_binds_no_old_question(self, w):
        """FM 14. The prompt that reopens the run answers nothing."""
        async with _session(w.p) as call:
            _agent_s, run_id, _old = await _asked_and_finished(w, call)
            reopened = await _act(call, w.person, run_id, type="prompt", body="One more thing")
        assert reopened.status_code == 201, reopened.text
        body = reopened.json()
        assert body["run"]["status"] == "in_progress"
        assert "reopens" in body["activity"]["content"]
        assert body["activity"]["in_reply_to"] is None

    async def test_the_reopening_prompt_cannot_select_an_old_option(self, w):
        async with _session(w.p) as call:
            _agent_s, run_id, _old = await _asked_and_finished(w, call)
            got = await _act(call, w.person, run_id, type="prompt", selected=["pg"])
        assert got.status_code == 422, got.text

    async def test_a_later_prompt_binds_no_old_question(self, w):
        async with _session(w.p) as call:
            _agent_s, run_id, _old = await _asked_and_finished(w, call)
            first = await _act(call, w.person, run_id, type="prompt", body="One more thing")
            assert first.status_code == 201, first.text
            later = await _act(call, w.person, run_id, type="prompt", body="And another")
            picked = await _act(call, w.person, run_id, type="prompt", selected=["pg"])
        assert later.status_code == 201, later.text
        assert later.json()["activity"]["in_reply_to"] is None
        assert picked.status_code == 422, picked.text

    async def test_a_new_question_after_the_reopen_takes_the_answer(self, w):
        async with _session(w.p) as call:
            agent, run_id, old = await _asked_and_finished(w, call)
            reopened = await _act(call, w.person, run_id, type="prompt", body="One more thing")
            assert reopened.status_code == 201, reopened.text
            asked = await _act(call, agent, run_id, **_select("New question?"))
            assert asked.status_code == 201, asked.text
            new = asked.json()["activity"]["id"]
            answer = await _act(call, w.person, run_id, type="prompt", selected=["pg"])
        assert answer.status_code == 201, answer.text
        assert answer.json()["activity"]["in_reply_to"] == new != old

    async def test_an_open_run_still_binds_its_question(self, w):
        """The control: with no finish, the answer binds as before."""
        task = _seed_task(w.p, w.org, ALICE, n=next(_numbers))
        async with _session(w.p) as call:
            agent = _in_session(w.agent, _key())
            claimed = await call(agent, "POST", f"/projects/tasks/{task}/claim", None)
            run_id = claimed.json()["agent_run_id"]
            asked = await _act(call, agent, run_id, **_select("Which database?"))
            answer = await _act(call, w.person, run_id, type="prompt", selected=["pg"])
        assert answer.status_code == 201, answer.text
        assert answer.json()["activity"]["in_reply_to"] == asked.json()["activity"]["id"]

    async def test_the_wire_shows_no_old_question_after_the_reopen(self, w):
        """Review P2. The run wire reads the same text, so a reopened run shows
        no open question that the server would refuse to bind. A new question
        shows, and after its answer the old one does not come back."""
        async with _session(w.p) as call:
            agent, run_id, _old = await _asked_and_finished(w, call)
            reopened = await _act(call, w.person, run_id, type="prompt", body="One more thing")
            assert reopened.status_code == 201, reopened.text
            after_reopen = await call(w.person, "GET", f"/projects/agent-runs/{run_id}", None)
            asked = await _act(call, agent, run_id, **_select("New question?"))
            new = asked.json()["activity"]["id"]
            while_asked = await call(w.person, "GET", f"/projects/agent-runs/{run_id}", None)
            answered = await _act(call, w.person, run_id, type="prompt", selected=["pg"])
            assert answered.status_code == 201, answered.text
            after_answer = await call(agent, "GET", f"/projects/agent-runs/{run_id}", None)
        assert after_reopen.json()["run"]["open_elicitation"] is None
        assert while_asked.json()["run"]["open_elicitation"]["id"] == new
        assert after_answer.json()["run"]["open_elicitation"] is None
