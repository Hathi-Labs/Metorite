"""Task 6098, item 1: a project task run does not read the private memory of
the member who assigned the task (R8).

A member assigns a task to ``agent:<name>``. The REAL sink
``agent_dispatch.on_event`` starts the run through the REAL
``executor.run_agent``, which binds the member as the run's memory id and
``solo_room=False``. The reply goes on the task timeline, and every member
with a grant on the project reads it. So ``memory_tools.remember`` must not
read that member's own memory there.

The rows (members, roles, project, grants, task, timeline) are real rows on
the H3 rehearsal catalog, read and written as its NOSUPERUSER NOBYPASSRLS
role. Two things stand in: the model (``_run_agent_inner`` calls the real
``remember`` tool, as a model would), and the Mem0 read
(``acb_memory.get_memory_context``), which records whose memory was asked
for and returns a marker.

Mutations this suite catches (R7):

* the check in ``remember`` removed, or ``_own_chat`` always True:
  ``test_a_task_run_does_not_read_the_assigners_memory`` goes red, because
  the assigner's marker lands on the task timeline.
* the check refuses every member read: ``test_the_members_own_chat_reads_their_memory``
  goes red.
* ``solo_room=False`` out of ``agent_dispatch._run_and_record``:
  ``test_a_task_run_from_the_members_own_chat_is_not_that_chat`` goes red.
* ``_in_task_run`` out of ``save_memory``:
  ``test_a_task_run_saves_nothing_for_the_assigner`` goes red (task 6171).
* the check refuses a room id: ``test_a_room_still_reads_its_own_compartment``
  goes red.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_task_run_memory_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("skill_projects", reason="skill-projects not installed")
pytest.importorskip("skill_my_tasks", reason="skill-my-tasks not installed")

from tests.unit._sandbox_tools_fakes import short_tmp  # noqa: F401 — a fixture

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_projects_agent_dispatch_actor_r8 import (  # noqa: F401
    EDITOR,
    _dispatch,
    armed,
    staff,
    work,
)
from tests.unit.test_projects_agent_dispatch_run import (  # noqa: F401
    AGENT,
    _timeline,
    board,
)

pytestmark = _DB_GATE


class _Mem0:
    """``get_memory_context``: records whose memory was asked for."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.marker = f"t6098-private-{uuid.uuid4().hex[:8]}"

    async def __call__(self, user_id: str, query: str) -> str:
        self.asked.append(user_id)
        return f"Past memory (use for continuity):\n- {self.marker}"


@pytest.fixture
def mem0(monkeypatch) -> _Mem0:
    import acb_memory

    fake = _Mem0()
    monkeypatch.setattr(acb_memory, "get_memory_context", fake)
    return fake


def _model_calls_remember(monkeypatch) -> list[str]:
    """``_run_agent_inner`` calls the real ``remember`` tool and answers
    with what it read, as a model that quotes its tool would."""
    from acb_skills.memory_tools import remember
    from orchestrator import executor

    said: list[str] = []

    async def inner(*_a: Any, **_kw: Any) -> dict[str, Any]:
        said.append(await remember("the launch plans"))
        return {"result": said[-1]}

    monkeypatch.setattr(executor, "_run_agent_inner", inner)
    return said


def test_a_task_run_does_not_read_the_assigners_memory(
    armed, mem0, monkeypatch, app_engine,  # noqa: F811
) -> None:
    from acb_skills.memory_tools import NOT_OWN_CHAT

    wb = armed.wb
    said = _model_calls_remember(monkeypatch)
    _dispatch(wb, AGENT)

    assert said == [NOT_OWN_CHAT]
    assert EDITOR not in mem0.asked
    rows = _timeline(wb)
    assert rows, "the sink wrote no timeline row"
    for r in rows:
        assert mem0.marker not in (r.body or "")
        assert mem0.marker not in json.dumps(dict(r.meta or {}))


def test_a_task_run_from_the_members_own_chat_is_not_that_chat(
    armed, mem0, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """Task 6171. The assigner can start the run from their own chat. The run
    then states that it is not solo, and never inherits the True of the chat."""
    from acb_skills.memory_tools import NOT_OWN_CHAT
    from orchestrator import executor

    said = _model_calls_remember(monkeypatch)
    token = executor._bind_solo_room(True)
    try:
        _dispatch(armed.wb, AGENT)
    finally:
        executor._release_solo_room(token)
    assert said == [NOT_OWN_CHAT]
    assert mem0.asked == []


def test_a_task_run_saves_nothing_for_the_assigner(
    armed, monkeypatch, app_engine,  # noqa: F811
) -> None:
    """Task 6171. Another member can write the words of the task, so a fact of
    the run never goes into the private memory of the assigner."""
    import acb_memory
    from acb_skills import memory_tools
    from orchestrator import executor

    kept: list[str] = []
    said: list[str] = []

    async def keep(scope: str, *_a: Any, **_kw: Any) -> None:
        kept.append(scope)

    async def inner(*_a: Any, **_kw: Any) -> dict[str, Any]:
        said.append(await memory_tools.save_memory("The owner likes blue."))
        return {"result": "Done."}

    monkeypatch.setattr(acb_memory, "add_memories_background", keep)
    monkeypatch.setattr(memory_tools, "_mem0_on", lambda: True)
    monkeypatch.setattr(executor, "_run_agent_inner", inner)
    _dispatch(armed.wb, AGENT)
    assert said == [memory_tools.NOT_IN_TASK_RUN]
    assert kept == []

    # The same tool, for the same member, in a run that no task started.
    _run(EDITOR, solo=True)
    assert kept == [EDITOR]


def _run(member: str, *, solo: bool | None) -> str:
    """The real ``run_agent`` with *member* as its memory id, and *solo* as
    the ``solo_room`` of its boundary."""
    from orchestrator import executor

    async def go() -> str:
        out = await executor.run_agent(
            "orchestrator", {"message": "x", "user_email": member}, solo_room=solo)
        return out["result"]

    return asyncio.run(go())


def test_the_members_own_chat_reads_their_memory(mem0, monkeypatch) -> None:
    _model_calls_remember(monkeypatch)
    assert mem0.marker in _run(EDITOR, solo=True)
    assert mem0.asked == [EDITOR]


def test_a_room_still_reads_its_own_compartment(mem0, monkeypatch) -> None:
    """A shared room binds ``room:<thread>`` as the memory id. That is the
    room's own compartment, so it reads, though the run is not solo."""
    from acb_skills.memory_tools import _set_memory_user_id, remember
    from orchestrator import executor

    room = f"room:t6098-{uuid.uuid4().hex[:8]}"

    async def go() -> str:
        executor._bind_solo_room(False)
        _set_memory_user_id(room)
        return await remember("the launch plans")

    assert mem0.marker in asyncio.run(go())
    assert mem0.asked == [room]


@pytest.mark.parametrize("solo", [False, None])
def test_a_run_that_is_not_the_members_own_reads_nothing(mem0, monkeypatch, solo) -> None:
    """A workflow, a background run or a headless turn binds False or
    nothing. Each reads nothing of the member's own memory."""
    from acb_skills.memory_tools import NOT_OWN_CHAT

    _model_calls_remember(monkeypatch)
    assert _run(EDITOR, solo=solo) == NOT_OWN_CHAT
    assert mem0.asked == []
