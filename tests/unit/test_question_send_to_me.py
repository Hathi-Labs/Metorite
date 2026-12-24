"""Task 5284 — "Send to me": the hermetic half (no database).

Spec: ``project-docs/specs/waiting_on_me.md`` (AP-16, "Send to me"). The R8
half is ``tests/unit/test_question_send_to_me_r8.py``.

This file holds the shape of the rule: the mirror of the CHECK of
``pm_agent_run_activities.type``, the one text of "the person a question is
for", the refusals of the route and the shape of its answer.

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py`` and ``F`` is
``gateway/routes/projects/filters.py``.

* H1. ``G`` ``ACTIVITY_TYPES`` loses ``addressed``, or a migration changes the
  CHECK alone. ``test_the_kinds_mirror_the_check``.
* H2. ``G`` ``addressee_of`` reads ``content.for`` before the column.
  ``test_addressee_of_reads_the_column_first``.
* H3. ``F`` ``ask_for_is_sql`` or ``addressed_answer_sql`` read ``content.for``
  again. ``test_the_readers_share_one_text``.
* H4. ``G`` ``_write_take``: a refusal after the insert.
  ``test_each_refusal_writes_nothing``.
* H5. ``G`` ``_write_take`` calls ``transition`` or ``_move_run``.
  ``test_the_take_moves_no_run``.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from fastapi import HTTPException, Response
from gateway.routes.projects import agent_questions, agent_runs, filters, rollup
from pydantic import ValidationError

MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"

RUN = "11111111-1111-1111-1111-111111111111"
QUESTION = "22222222-2222-2222-2222-222222222222"
ME = "taker@take.test"


def _check_kinds() -> set[str]:
    """The kinds of ``pm_agent_run_activities.type`` as the DATABASE holds
    them: the LAST CHECK of the tree that names the table, in numeric order."""
    numbered = [p for p in MIGRATIONS.glob("*.sql") if re.match(r"\d+_", p.name)]
    latest: str | None = None
    for path in sorted(numbered, key=lambda p: int(p.name.split("_", 1)[0])):
        sql = "\n".join(re.sub(r"--.*$", "", line)
                        for line in path.read_text(encoding="utf-8").splitlines())
        if "pm_agent_run_activities" not in sql:
            continue
        for match in re.finditer(r"CHECK\s*\(\s*type\s*=\s*ANY\s*\(\s*ARRAY\s*\[(.*?)\]",
                                 sql, re.S):
            latest = match.group(1)
    assert latest is not None
    return set(re.findall(r"'([a-z_]+)'", latest))


def _person(email: str = ME, org: str = "org-a") -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:projects"]), organization_id=org)


class _Result:
    def __init__(self, row: Any = None) -> None:
        self._row = row

    def fetchone(self) -> Any:
        return self._row

    def scalar(self) -> Any:
        return None


class _Db:
    """Counts each INSERT. A refusal must leave the count at zero."""

    def __init__(self) -> None:
        self.inserts = 0

    async def execute(self, statement: Any, params: Any = None) -> _Result:
        if "INSERT INTO pm_agent_run_activities" in str(statement):
            self.inserts += 1
            return _Result(SimpleNamespace(id="a1", type=filters.ADDRESSED_TYPE))
        return _Result()


def _question(**content: Any) -> SimpleNamespace:
    return SimpleNamespace(id=QUESTION, content=content, content_metadata=None,
                           addressee=content.get("for"))


@pytest.fixture
def take(monkeypatch):
    """``_write_take`` with the reads faked. Returns ``(db, run, call)``."""
    state = SimpleNamespace(question=_question(body="Merge?"), ask_for=ME)

    async def newest(db: Any, run_id: str) -> Any:
        return state.question

    async def ask_for_of(db: Any, run: Any, raw: str | None) -> str | None:
        if state.ask_for is None:
            raise agent_runs._ask_for_refused()
        return state.ask_for

    async def name(db: Any, email: str) -> str:
        return "Taker"

    async def comment(db: Any, run: Any, made: Any, **kw: Any) -> Any:
        assert kw["quiet"] is True and kw["question"] is False
        return made

    monkeypatch.setattr(agent_runs, "_newest_open_question", newest)
    monkeypatch.setattr(agent_runs, "ask_for_of", ask_for_of)
    monkeypatch.setattr(agent_runs, "_member_name", name)
    monkeypatch.setattr(agent_runs, "_comment", comment)
    db = _Db()
    run = SimpleNamespace(id=RUN, task_id="t1", status="awaiting", member_email="m@take.test")

    async def call() -> Any:
        return await agent_runs._write_take(db, run, _person(), QUESTION, "k")

    return db, run, state, call


class TestTheKinds:

    def test_the_kinds_mirror_the_check(self) -> None:
        """H1. ``ACTIVITY_TYPES`` is the CHECK of the newest migration."""
        assert set(agent_runs.ACTIVITY_TYPES) == _check_kinds()
        assert filters.ADDRESSED_TYPE in agent_runs.ACTIVITY_TYPES

    def test_no_agent_and_no_body_writes_the_kind(self) -> None:
        """The activities route refuses the kind: only the take writes it."""
        assert filters.ADDRESSED_TYPE not in agent_runs.AGENT_TYPES
        with pytest.raises(ValidationError):
            agent_runs.ActivityIn(type=filters.ADDRESSED_TYPE, body="x", idempotency_key="k")

    def test_the_key_is_stable_and_short(self) -> None:
        key = agent_runs.take_key(QUESTION, ME)
        assert key == agent_runs.take_key(QUESTION, ME)
        assert key != agent_runs.take_key(QUESTION, "other@take.test")
        assert len(agent_runs.take_key(QUESTION, "x" * 254)) <= 128


class TestTheOneText:

    def test_addressee_of_reads_the_column_first(self) -> None:
        """H2. The column of ``question_cols`` wins over ``content.for``. A row
        read with no such column keeps the old read."""
        taken = SimpleNamespace(content={"for": None}, addressee="Taker@Take.test")
        assert agent_runs.addressee_of(taken) == "taker@take.test"
        named = SimpleNamespace(content={"for": "a@take.test"}, addressee="b@take.test")
        assert agent_runs.addressee_of(named) == "b@take.test"
        assert agent_runs.addressee_of(SimpleNamespace(content={}, addressee=None)) is None
        assert agent_runs.addressee_of(SimpleNamespace(content={"for": "a@take.test"})) \
            == "a@take.test"

    def test_the_readers_share_one_text(self) -> None:
        """H3. Each SQL reader of "the person a question is for" reads
        ``addressee_sql``, and the newest ``addressed`` row wins."""
        one = filters.addressee_sql("q")
        assert "ORDER BY adq.seq DESC LIMIT 1" in one and "'addressed'" in one
        assert one in filters.ask_for_is_sql("q", ":me")
        assert filters.addressee_sql("aq") in filters.addressed_answer_sql("p")
        assert filters.addressee_sql("fn") in agent_runs.asked_you_sql("r.id")
        assert agent_runs.question_cols("a") in agent_runs._OPEN_ELICITATIONS_SQL
        newest = inspect.getsource(agent_runs._newest_open_question)
        assert "question_cols('a')" in newest
        assert "q.addressee AS asked" in inspect.getsource(rollup._waits)
        assert "addressee_of(question)" in inspect.getsource(agent_questions.question_row)


class TestTheRefusals:

    async def test_the_success_shape(self, take) -> None:
        db, _run, _state, call = take
        written = await call()
        assert written.created and written.commented and db.inserts == 1

    async def test_each_refusal_writes_nothing(self, take) -> None:
        """H4. Each refusal comes before the insert."""
        db, run, state, call = take
        run.status = "completed"
        with pytest.raises(HTTPException) as got:
            await call()
        assert (got.value.status_code, got.value.detail["error"]) == (
            409, agent_runs.TAKE_NOT_OPEN)
        run.status = "awaiting"
        state.question = None
        with pytest.raises(HTTPException) as got:
            await call()
        assert got.value.detail["error"] == agent_runs.TAKE_NOT_OPEN
        state.question = SimpleNamespace(id="another", content={}, content_metadata=None,
                                         addressee=None)
        with pytest.raises(HTTPException) as got:
            await call()
        assert got.value.detail["error"] == agent_runs.TAKE_NOT_OPEN
        state.question = SimpleNamespace(id=QUESTION, content={},
                                         content_metadata={"request": {"kind": "archive"}},
                                         addressee=None)
        with pytest.raises(HTTPException) as got:
            await call()
        assert got.value.detail["error"] == agent_runs.TAKE_NOT_OPEN
        state.question = _question(body="Merge?", **{"for": "boss@take.test"})
        with pytest.raises(HTTPException) as got:
            await call()
        assert (got.value.status_code, got.value.detail["error"]) == (
            409, agent_runs.TAKE_HAS_DECIDER)
        state.question = _question(body="Merge?")
        state.ask_for = None
        with pytest.raises(HTTPException) as got:
            await call()
        assert (got.value.status_code, got.value.detail["error"]) == (
            403, agent_runs.TAKE_REFUSED)
        assert db.inserts == 0

    def test_the_take_moves_no_run(self) -> None:
        """H5. The take writes no status: no transition and no move."""
        source = inspect.getsource(agent_runs._write_take)
        for name in ("transition(", "_move_run(", "last_activity_at ="):
            assert name not in source
        assert "ask_for_of(" in source

    async def test_the_route_is_dark_and_for_people(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
        with pytest.raises(HTTPException) as got:
            await agent_runs.take_agent_question(RUN, QUESTION, Response(), user=_person())
        assert got.value.status_code == 404
        monkeypatch.setattr(get_settings(), "agent_questions_orgs", "*")
        monkeypatch.setattr(agent_runs, "_agent_via", lambda user: "mcp:x")
        with pytest.raises(HTTPException) as got:
            await agent_runs.take_agent_question(RUN, QUESTION, Response(), user=_person())
        assert got.value.status_code == 403
