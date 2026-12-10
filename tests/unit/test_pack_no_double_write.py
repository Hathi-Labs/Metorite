"""WS-67 OA-8i: no double write between a pack and its specialist in one turn.

``project-docs/specs/one_assistant_context.md`` §4.3.2, "As built, OA-8i".
OA-8e run 4, ``mix_task_from_mail`` turn 2 (repeats 2 and 3): the run held
``email`` and ``projects``, and the Projects specialist stayed. The one
assistant made the task with its own pack tool, then handed the same task to
``projects-assistant``, which made it again. Two cards, two writes.

The guard only refuses. Each case names, in its docstring, the mutation that
turns it red (R7).

1. Forward: a write tool of a pack, then a hand-off to its owner -> refused,
   on every hand-off seam. A cancelled card counts as a write.
2. A read-only tool, then a hand-off -> it runs.
3. Reverse: a hand-off, then a write tool of the owner's pack -> refused,
   while the specialist tool stays in the run. A hand-off that failed or
   timed out still refuses the write, with its own text.
3b. Task 1533: after a hand-off ended and reported its calls, a pack write
   refuses only when the hand-off did the same kind of write. The cases run
   the real streaming seam, through ``call_agent`` and the specialist tool.
4. One model step with both calls: exactly one runs, in either order.
5. Email and CRM parity. Both directions hold only while the specialist tool
   stays in the run, so the email setup hand-off stays open after a mail read.
6. The order of the answers: an older refusal keeps its text.
7. Flag off: no record, so nothing changes.

Run: ``uv run pytest tests/unit/test_pack_no_double_write.py -q``.
"""
from __future__ import annotations

import asyncio
import contextlib
import types
from collections.abc import Iterator
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_skills import skill_families as sf
from acb_skills import tool_annotations as ta
from acb_skills import tool_packs as tp
from orchestrator import _tool_injection as ti
from orchestrator import executor as ex

from tests.unit import test_loader_replaces_handoff as L
from tests.unit._egress_mark_store import install_memory_mark_store
from tests.unit._projects_agent_fakes import approve, deny, empty_list, fake_gateway
from tests.unit.test_tool_packs_choice import CONFIG, MEMBER, ORG, SESSION

PA = "projects-assistant"
EA = "email-assistant"
CRM = "crm-assistant"
#: Each Projects pack but ``projects-reports`` (PJP-2), so the loader cannot
#: reach the owner and the specialist stays. That is the case when an admin
#: turns the reports family off. ``packs_on`` adds the reports pack wherever
#: ``projects-plan`` is on (``tool_packs.FOLLOWS``).
PROJ = frozenset(("projects", "projects-plan", "projects-structure", "projects-bulk",
                  "projects-reminders", "projects-authority", "projects-cycles",
                  "projects-waiting"))
UUID = "0b0b0b0b-0000-4000-8000-0000000000b1"
#: The turn of OA-8e run 4 on the Tasks page. The surface loads the core
#: pack, and the plan and structure packs cannot join it, so the specialist
#: tool stays (the "Open gap" of §4.3.2).
WORDS = "Make a task from it"

_READ_ONLY = {"read_only": True, "destructive": False, "idempotent": True, "open_world": False}
_WRITE = {"read_only": False, "destructive": False, "idempotent": False, "open_world": False}


@pytest.fixture
def store(monkeypatch) -> Any:
    return install_memory_mark_store(monkeypatch)


@pytest.fixture(autouse=True)
def _facts_tools_stay(monkeypatch: pytest.MonkeyPatch) -> None:
    """The base of an org on ``CRM_QUESTIONS_ORGS``, as ``test_projects_packs``
    pins it. The plan and structure packs then do not fit beside the core
    pack, so the specialist stays."""
    monkeypatch.setattr(ti, "_facts_removed", ti._facts_withheld)


@pytest.fixture
def agents() -> list[Any]:
    return L._fresh()


async def _apply_on(agents: list[Any], words: str = WORDS, surface: str = "tasks",
                    allowed: frozenset[str] = PROJ) -> Any:
    """The real layer (a) of one member turn, as ``executor._apply_pack_turn``
    runs it."""
    from orchestrator.agents import PACK_DELEGATION_BULLETS

    with L._tenant():
        turn = await tp.begin_turn(ORG, SESSION, MEMBER, words, surface)
        return await ti._apply_tool_packs(
            agents, turn, L._run_ctx(), allowed=allowed, agent_name="orchestrator",
            tool_scope=list(CONFIG["tool_scope"]), agent_config=CONFIG,
            bullets=PACK_DELEGATION_BULLETS, offer_loader=True)


def _tool(agents: list[Any], name: str) -> Any:
    return next(t for t in agents[0].default_options["tools"] if ti._tool_name(t) == name)


def _posts(calls: list[dict]) -> list[dict]:
    return [c for c in calls if c["method"] == "POST"]


def _gateway(call: dict) -> Any:
    if call["method"] == "POST":
        return {"id": UUID, "title": (call.get("json") or {}).get("title", ""), "number": 7}
    return empty_list(call)


@contextlib.contextmanager
def _queue() -> Iterator[None]:
    """The run queue of a streamed chat run, so a specialist tool goes through
    the streaming seam (``executor._run_sub_agent_streaming``)."""
    token = ex._active_run_queue.set(asyncio.Queue())
    try:
        yield
    finally:
        ex._active_run_queue.reset(token)


async def _held_projects(agents: list[Any]) -> Any:
    """The run of the defect: it holds the core pack, the specialist stays,
    and the hand-off is open before any call."""
    applied = await _apply_on(agents)
    assert applied is not None and applied.record.slugs == ("projects",), "non-vacuity"
    assert PA not in applied.record.via_loader and PA not in applied.record.replaced
    assert "projects_assistant" in L._names(agents[0].default_options["tools"])
    assert type(_tool(agents, "create_personal_task")).__name__ == "_StrictTool"
    return applied


def _wrote(tool: str) -> str:
    return tp.LEGACY_WROTE_HANDOFF_REFUSED.format(tool=tool)


# ── 1. Forward: a pack write, then a hand-off ───────────────────────────────


async def test_a_task_made_by_the_pack_refuses_each_hand_off_to_the_specialist(
    store, agents, monkeypatch,
) -> None:
    """OA-8e run 4: ``create_personal_task``, then a hand-off of the same task.
    The hand-off answers the refusal on each seam: ``call_agent``, the
    streaming seam and the specialist tool. One card, one write, no sub-run.
    Mutation: drop the record of the write in ``PackRun.write_refusal`` ->
    each hand-off runs -> red. Mutation: drop the ``wrote_refusal`` step of
    ``PackRun.refusal`` -> red."""
    ran = L._fake_run_agent(monkeypatch)
    asked = approve(monkeypatch)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open", lambda: True)
    calls = fake_gateway(monkeypatch, _gateway)
    applied = await _held_projects(agents)
    make = _tool(agents, "create_personal_task")
    specialist = _tool(agents, "projects_assistant")
    with L._in_run(applied):
        assert tp.delegation_refusal(PA) is None, "non-vacuity: open before the write"
        made = await make.func(title="Confirm 250 boards for Priya")
        direct = await L.agent_tools.call_agent(PA, "Make a task from the mail of Priya")
        seam = await ex._run_sub_agent_streaming(PA, "Make a task", "r-sub", asyncio.Queue())
        with _queue():
            via_tool = await specialist.func(task="Make a task from the mail of Priya")
    want = _wrote("create_personal_task")
    assert str(made).startswith("Captured"), made
    assert direct == seam == via_tool == want
    assert ran == [] and len(asked) == 1 and len(_posts(calls)) == 1
    assert applied.record.wrote == {PA: "create_personal_task"} and applied.record.handed == set()
    assert "create_personal_task" in want and "projects" not in want.lower()


async def test_a_cancelled_card_still_refuses_the_hand_off(store, agents, monkeypatch) -> None:
    """The member cancels the card. The tool answers ``Cancelled`` as a plain
    result, so the seam cannot tell it from a write. The write is recorded
    before the gate, so the model cannot try the same work again through the
    specialist. Mutation: record the write after the call only when the
    answer is no cancel -> the hand-off runs -> red."""
    ran = L._fake_run_agent(monkeypatch)
    asked = deny(monkeypatch)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open", lambda: True)
    calls = fake_gateway(monkeypatch, _gateway)
    applied = await _held_projects(agents)
    with L._in_run(applied):
        made = await _tool(agents, "create_personal_task").func(title="Order the bearings")
        out = await L.agent_tools.call_agent(PA, "Make the task: order the bearings")
    assert str(made).startswith("Declined:"), made  # HRD-7: the one table
    assert len(asked) == 1 and _posts(calls) == []
    assert out == _wrote("create_personal_task") and ran == []


# ── 2. A read, then a hand-off ──────────────────────────────────────────────


async def test_a_read_only_call_leaves_the_hand_off_open(store, agents, monkeypatch) -> None:
    """``find_tasks`` is marked read-only in the risk registry, so it records
    nothing, and the hand-off runs. Mutation: count every pack call as a
    write (drop the ``annotated_read_only`` test) -> red."""
    ran = L._fake_run_agent(monkeypatch)
    fake_gateway(monkeypatch, _gateway)
    applied = await _held_projects(agents)
    assert ta.get_annotations("find_tasks")["read_only"] is True, "non-vacuity"
    with L._in_run(applied):
        await _tool(agents, "find_tasks").func(query="boards")
        out = await L.agent_tools.call_agent(PA, "Show the burndown of Website Relaunch")
    assert ran == [PA] and "ran" in out
    assert applied.record.wrote == {} and applied.record.handed == {PA}


# ── 3. Reverse: a hand-off, then a pack write ───────────────────────────────


async def test_a_pack_write_after_a_hand_off_to_its_owner_refuses(
    store, agents, monkeypatch,
) -> None:
    """The specialist had the work, and the specialist tool stays in the run.
    A write tool of its pack then answers the short refusal, shows no card and
    sends nothing. The hand-off stays open, so the step keeps a path. A read
    still runs. Mutation: drop the ``handed`` check of
    ``PackRun.write_refusal`` -> the second write lands -> red."""
    ran = L._fake_run_agent(monkeypatch)
    asked = approve(monkeypatch)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open", lambda: True)
    calls = fake_gateway(monkeypatch, _gateway)
    applied = await _held_projects(agents)
    with L._in_run(applied):
        handed = await L.agent_tools.call_agent(PA, "Make a task from the mail of Priya")
        made = await _tool(agents, "create_personal_task").func(title="Confirm 250 boards")
        read = await _tool(agents, "find_tasks").func(query="boards")
        again = await L.agent_tools.call_agent(PA, "Also set its due date to Friday")
    assert "ran" in handed and ran == [PA, PA] and "ran" in again
    assert made == tp.HANDED_WRITE_REFUSED.format(tool="create_personal_task")
    assert asked == [] and _posts(calls) == [] and not str(read).startswith("Not run")
    assert applied.record.wrote == {} and applied.record.handed == {PA}


def _failed(tool: str = "create_personal_task") -> str:
    return tp.HANDED_FAILED_WRITE_REFUSED.format(tool=tool)


async def test_a_failed_hand_off_on_the_streaming_seam_still_refuses_with_its_own_text(
    store, agents, monkeypatch,
) -> None:
    """The specialist tool goes through ``_run_sub_agent_streaming``, which
    records the hand-off before any work. Here the sub-run fails at its load.
    A failed specialist may have written part of the work, so the write still
    refuses. The answer says that the hand-off did not finish, so the model
    does not hand the step over again (OA-8i review, P2). Mutation: ask the
    seam with ``starts=False`` -> no record -> the write lands -> red.
    Mutation: drop the ``handed_failed`` branch of ``write_refusal`` -> the
    answer sends the model back to the failed hand-off -> red."""
    started: list[str] = []

    async def no_load(name: str, **_k: Any) -> Any:
        started.append(name)
        raise RuntimeError("the test stops the sub-run at the load")

    monkeypatch.setattr(ex, "_load_agent_off_loop", no_load)
    calls = fake_gateway(monkeypatch, _gateway)
    approve(monkeypatch)
    applied = await _held_projects(agents)
    with L._in_run(applied), _queue():
        out = await _tool(agents, "projects_assistant").func(task="Make a task from it")
        made = await _tool(agents, "create_personal_task").func(title="Confirm 250 boards")
    assert started == [PA], "non-vacuity: the hand-off passed its refusal"
    assert "failed" in str(out), out
    assert applied.record.handed == {PA} and applied.record.handed_failed == {PA}
    assert made == _failed() and _posts(calls) == []
    assert "did not finish" in made and "hand this step over" not in made


async def test_a_timed_out_hand_off_counts_as_not_finished(store, agents, monkeypatch) -> None:
    """``call_agent`` stops a slow sub-run at its time limit. The sub-run may
    have written already, so the write refuses, with the text of a hand-off
    that did not finish. Mutation: record the end of the hand-off only in
    the ``except`` of the seam, not in its ``finally`` -> a cancel records
    nothing -> red."""

    async def slow_load(_name: str, **_k: Any) -> Any:
        await asyncio.sleep(5)

    monkeypatch.setattr(ex, "_load_agent_off_loop", slow_load)
    monkeypatch.setattr(L.agent_tools, "_SUB_AGENT_TIMEOUT", 0.05)
    calls = fake_gateway(monkeypatch, _gateway)
    approve(monkeypatch)
    applied = await _held_projects(agents)
    with L._in_run(applied), _queue():
        out = await L.agent_tools.call_agent(PA, "Make a task from the mail of Priya")
        made = await _tool(agents, "create_personal_task").func(title="Confirm 250 boards")
    assert "timed out" in str(out), out
    assert applied.record.handed_failed == {PA} and made == _failed()
    assert _posts(calls) == []


def test_a_hand_off_that_finished_keeps_the_plain_answer() -> None:
    """Only a hand-off that did not finish changes the answer, and only an
    owner that a hand-off reached is recorded. Mutation: record every end as
    failed -> red."""
    some = _record(("projects",))
    some.handoff_ended(PA, finished=False)
    assert some.handed_failed == set(), "no hand-off started"
    some.handoff_starts(PA)
    tp.handoff_ended(PA, {tp.PACKS_KEY: some}, finished=True)
    assert some.write_refusal(PA, "create_task") == tp.HANDED_WRITE_REFUSED.format(
        tool="create_task")
    tp.handoff_ended(PA, {tp.PACKS_KEY: some}, finished=False)
    assert some.write_refusal(PA, "create_task") == _failed("create_task")
    tp.handoff_ended(PA, None, finished=False)  # no record: nothing, and no raise


async def test_a_stop_before_the_sub_run_starts_still_counts_as_not_finished(
    store, agents, monkeypatch,
) -> None:
    """The seam records the hand-off, then awaits the mail mark and the
    working set before its work. A time-out there must still reach the
    ``finally``, so the record learns that the hand-off did not finish.
    Mutation: move the two awaits back before the ``try`` -> the cancel skips
    the ``finally`` -> ``handed_failed`` stays empty -> red."""
    loads: list[str] = []

    async def slow_set(*_a: Any, **_k: Any) -> Any:
        await asyncio.sleep(5)
        return None, ""

    async def load(name: str, **_k: Any) -> Any:
        loads.append(name)
        raise AssertionError("the sub-run must not reach the load")

    monkeypatch.setattr(ex, "_email_working_set_for", slow_set)
    monkeypatch.setattr(ex, "_load_agent_off_loop", load)
    monkeypatch.setattr(L.agent_tools, "_SUB_AGENT_TIMEOUT", 0.05)
    fake_gateway(monkeypatch, _gateway)
    approve(monkeypatch)
    applied = await _held_projects(agents)
    with L._in_run(applied), _queue():
        out = await L.agent_tools.call_agent(PA, "Make a task from the mail of Priya")
        made = await _tool(agents, "create_personal_task").func(title="Confirm 250 boards")
    assert "timed out" in str(out) and loads == []
    assert applied.record.handed_failed == {PA} and made == _failed()


# ── 3b. Task 1533: a hand-off that reported its calls ───────────────────────
#
# Production, 2026-11-03: the one assistant handed "create a task, assign
# Kiran and Veena, watch it" to the specialist. The hand-off made the task and
# watched it. Then the pack tool ``set_reminder`` was refused, and the
# member's reminder was never set. After a hand-off ended and reported its
# calls, a pack write refuses only when the hand-off did the same kind of
# write (``tool_packs.write_kind``).

#: The turn of the defect on the Tasks page. The surface loads the core pack
#: and the words load the reminders pack. The specialist stays.
REMIND = "Make a task for Kiran and Veena, watch it, and remind me in 30 minutes"


def _handed(tool: str) -> str:
    return tp.HANDED_WRITE_REFUSED.format(tool=tool)


async def _held_reminders(agents: list[Any]) -> Any:
    """The run of the defect: the core pack and the reminders pack, and the
    specialist tool stays."""
    applied = await _apply_on(agents, REMIND)
    assert applied is not None and set(applied.record.slugs) == {"projects", "projects-reminders"}
    assert PA not in applied.record.replaced and PA not in applied.record.via_loader
    assert "projects_assistant" in L._names(agents[0].default_options["tools"]), "non-vacuity"
    return applied


def _seam(monkeypatch, tmp_path, calls: list[str]) -> list[str]:
    """The REAL streaming seam (``executor._run_sub_agent_streaming``) with a
    stub load and a stub batch run of the specialist. The sub-run reports the
    calls *calls*, in the shape of ``executor._tool_calls_of``. Returns the
    names of the sub-runs that ran."""
    ran: list[str] = []

    class _Loaded:
        def __init__(self, name: str, **_k: Any) -> None:
            self.agent_dir = tmp_path / "agent"
            self.agent_dir.mkdir(exist_ok=True)
            self.agent_name = name
            self.config: dict[str, Any] = {}

        def build_agents(self) -> list[Any]:
            return [types.SimpleNamespace(name=self.agent_name)]

        def __enter__(self) -> _Loaded:
            return self

        def __exit__(self, *_a: Any) -> bool:
            return False

    async def run_agent(name: str, payload: dict, **_k: Any) -> dict:
        ran.append(name)
        return {"result": "Done.", "tool_calls": [
            {"name": n, "args": {}, "result": "ok", "success": True} for n in calls]}

    async def nothing(*_a: Any, **_k: Any) -> None:
        return None

    async def empty(*_a: Any, **_k: Any) -> str:
        return ""

    monkeypatch.setattr(ex, "run_agent", run_agent)
    monkeypatch.setattr(ex, "load_agent", _Loaded)
    monkeypatch.setattr(ex, "build_integrations", lambda *a, **k: ({}, {}))
    monkeypatch.setattr(ex, "_assert_may_run_agent", nothing)
    monkeypatch.setattr(ex, "_get_current_head", empty)
    monkeypatch.setattr(ex, "_settle_agent_push", empty)
    return ran


async def _hand(path: str, agents: list[Any], task: str) -> str:
    """A hand-off to the specialist on *path*: ``call_agent``, which asks
    the rule and then the streaming seam asks it again for the same sub-run,
    or the specialist tool, which reaches the seam alone."""
    if path == "call_agent":
        return await L.agent_tools.call_agent(PA, task)
    return await _tool(agents, "projects_assistant").func(task=task)


def _cards_on(monkeypatch) -> list[dict]:
    approve(monkeypatch)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open", lambda: True)
    return fake_gateway(monkeypatch, _gateway)


PATHS = pytest.mark.parametrize("path", ["call_agent", "specialist"])


@PATHS
async def test_the_production_turn_sets_the_reminder_after_the_hand_off(
    store, agents, monkeypatch, tmp_path, path: str,
) -> None:
    """Task 1533 through the real seam. The hand-off made a task, assigned it
    and watched it. The reminder is a write of another kind, so it runs and
    posts. A later hand-off to the specialist then refuses with the reminder
    named, as after a write before any hand-off. Mutation: drop ``calls=`` at
    the ``finally`` of ``_run_sub_agent_streaming`` -> the hand-off reads as
    unknown -> red. Mutation: count the second start of one sub-run again
    (fix round 1, P1) -> the ``call_agent`` hand-off stays open -> red.
    Mutation: drop the ``wrote_after`` record of ``PackRun.write_refusal`` ->
    the later hand-off runs -> red."""
    ran = _seam(monkeypatch, tmp_path, ["create_task", "assign", "watch"])
    calls = _cards_on(monkeypatch)
    applied = await _held_reminders(agents)
    with L._in_run(applied), _queue():
        handed = await _hand(path, agents, "Create a task, assign Kiran and Veena, watch it")
        reminded = await _tool(agents, "set_reminder").func(title="Check the task", in_minutes=30)
        again = await L.agent_tools.call_agent(PA, "Also set its due date to Friday")
    assert ran == [PA] and handed == "Done.", handed
    assert applied.record.handed_open == {PA: set()} and applied.record.handed_unknown == set()
    assert applied.record.handed_kinds == {PA: {"task.create", "task.update", "watch"}}
    assert not str(reminded).startswith("Not run"), reminded
    assert [c["path"] for c in _posts(calls)] == ["/projects/my/reminders"], calls
    assert applied.record.wrote_after == {PA: "set_reminder"}
    assert again == _wrote("set_reminder") and ran == [PA]


@PATHS
@pytest.mark.parametrize("reported", ["create_task", "create_tasks"], ids=["same-tool", "bulk"])
async def test_a_write_of_a_kind_that_the_hand_off_did_refuses(
    store, agents, monkeypatch, tmp_path, path: str, reported: str,
) -> None:
    """The hand-off made a task, with ``create_task`` or with the bulk
    sibling ``create_tasks``. The pack tools ``create_task`` and
    ``create_personal_task`` make a task too, so each refuses and posts
    nothing. A reminder still runs. Mutation: compare the tool names in
    place of ``write_kind`` -> ``create_personal_task`` lands -> red."""
    _seam(monkeypatch, tmp_path, [reported])
    calls = _cards_on(monkeypatch)
    applied = await _held_reminders(agents)
    with L._in_run(applied), _queue():
        await _hand(path, agents, "Make a task: confirm 250 boards")
        personal = await _tool(agents, "create_personal_task").func(title="Confirm 250 boards")
        team = await _tool(agents, "create_task").func(project_id=UUID, title="Confirm 250 boards")
        reminded = await _tool(agents, "set_reminder").func(title="Check the boards", in_minutes=30)
    assert personal == _handed("create_personal_task") and team == _handed("create_task")
    assert not str(reminded).startswith("Not run"), reminded
    assert [c["path"] for c in _posts(calls)] == ["/projects/my/reminders"], calls


@pytest.mark.parametrize("nested", ["call_agent", "call_agent_background"])
async def test_a_hand_off_that_handed_work_on_refuses_every_write(
    store, agents, monkeypatch, tmp_path, nested: str,
) -> None:
    """The sub-run handed work to another agent. That agent's calls are not
    reported, so the work of the hand-off is not known, and the reminder
    refuses as before task 1533. Mutation: drop ``_hands_work_on`` from
    ``PackRun.handoff_ended`` -> the reminder lands -> red."""
    _seam(monkeypatch, tmp_path, ["create_task", nested])
    calls = _cards_on(monkeypatch)
    applied = await _held_reminders(agents)
    with L._in_run(applied), _queue():
        await _hand("call_agent", agents, "Make a task and tell the team")
        reminded = await _tool(agents, "set_reminder").func(title="Check the task", in_minutes=30)
    assert reminded == _handed("set_reminder") and _posts(calls) == []
    assert applied.record.handed_unknown == {PA}


def test_one_sub_run_asked_twice_is_one_hand_off() -> None:
    """``call_agent`` asks with ``starts=True``, and the streaming seam asks
    again for the same sub-run. The end of that run closes it. A second run
    that is still open refuses. Mutation: count each start (fix round 1, P1)
    -> the first run stays open -> red."""
    run = _record(("projects",))
    ctx = {tp.PACKS_KEY: run}
    assert tp.delegation_refusal(PA, ctx, starts=True, run_id="r-1") is None
    assert tp.delegation_refusal(PA, ctx, starts=True, run_id="r-1") is None
    assert run.handed_open == {PA: {"r-1"}}
    assert run.write_refusal(PA, "set_reminder") == _handed("set_reminder"), "open"
    tp.handoff_ended(PA, ctx, finished=True, tools=["create_task"], run_id="r-1")
    assert run.handed_open == {PA: set()}
    assert tp.delegation_refusal(PA, ctx, starts=True, run_id="r-2") is None
    assert run.write_refusal(PA, "set_reminder") == _handed("set_reminder"), "r-2 is open"
    tp.handoff_ended(PA, ctx, finished=True, tools=["comment"], run_id="r-2")
    assert run.write_refusal(PA, "set_reminder") is None


def test_a_write_after_the_hand_offs_ended_refuses_a_later_hand_off() -> None:
    """Fix round 1, P1: a write that runs after the hand-offs ended is
    recorded. A later hand-off to the owner refuses with the text of a write
    before any hand-off. The ask that frames an answer after a fan-out keeps
    its answer, and a refused start opens no run. Mutation: drop the
    ``wrote_after`` record -> the later hand-off runs -> red."""
    run = _record(("projects",))
    ctx = {tp.PACKS_KEY: run}
    assert tp.delegation_refusal(PA, ctx, starts=True, run_id="r-1") is None
    tp.handoff_ended(PA, ctx, finished=True, tools=["create_task", "watch"], run_id="r-1")
    assert run.write_refusal(PA, "set_reminder") is None
    assert run.write_refusal(PA, "create_task") == _handed("create_task")
    assert run.wrote_after == {PA: "set_reminder"} and run.wrote == {}
    assert tp.delegation_refusal(PA, ctx, starts=True, run_id="r-2") == _wrote("set_reminder")
    assert tp.delegation_refusal(PA, ctx) is None, "the ask of a fan-out keeps its answer"
    assert run.handed_open == {PA: set()}


def test_an_open_or_unreported_hand_off_refuses_every_write() -> None:
    """A hand-off still open, one that reported no calls, one that did not
    finish and one with no run id may do any work. Mutation: treat each as
    'did not do that kind' -> red."""
    run = _record(("projects",))
    run.handoff_starts(PA, "r-1")
    assert run.write_refusal(PA, "set_reminder") == _handed("set_reminder")
    tp.handoff_ended(PA, {tp.PACKS_KEY: run}, finished=True, tools=["create_task"], run_id="r-1")
    assert run.write_refusal(PA, "set_reminder") is None
    for start, end, tools in (("r-2", "r-2", []), ("", "", ["create_task"]),
                              ("r-3", "", ["create_task"])):
        again = _record(("projects",))
        again.handoff_starts(PA, start)
        tp.handoff_ended(PA, {tp.PACKS_KEY: again}, finished=True, tools=tools, run_id=end)
        assert again.write_refusal(PA, "set_reminder") == _handed("set_reminder"), (start, end)
    failed = _record(("projects",))
    failed.handoff_starts(PA, "r-4")
    tp.handoff_ended(PA, {tp.PACKS_KEY: failed}, finished=False, tools=["comment"], run_id="r-4")
    assert failed.write_refusal(PA, "set_reminder") == _failed("set_reminder")


def test_the_write_kinds_cover_each_projects_write() -> None:
    """``WRITE_KINDS`` names a kind for each write tool of the Projects packs,
    and for nothing else. A new Projects write must join a kind, or it
    matches only itself and its siblings write twice. The bulk sibling makes
    a task, as ``create_task`` does. Mutation: drop ``create_tasks`` from
    the ``task.create`` kind -> red."""
    import skill_projects  # noqa: F401  (it registers the risk marks)
    from acb_skills.subagent_contract import annotated_read_only

    # CAL-1a: `calendar-day` has the same owner but holds day-planner tools of
    # skill-my-tasks. They are not Projects writes: a plan is proposed and then
    # applied by the server, and `HELD_OFF_PACK_WRITES` classifies them.
    owner = {slug for slug in sf.pack_slugs()
             if sf.SKILL_FAMILIES[slug].get("owner") == PA and slug != "calendar-day"}
    # P-1b (task 3922): mail-tasks holds one write that makes a task.
    # CAL-6a (task 1680): calendar-day-state holds two reads and no write.
    # FORGE-W4: projects-agents holds the start and the stop of a coding agent.
    assert owner == PROJ | {"projects-reports", "mail-tasks", "calendar-day-state",
                            tp.AGENTS_PACK}, "non-vacuity"
    writes = {name for slug in owner for name in sf.SKILL_FAMILIES[slug]["tools"]
              if not annotated_read_only(name) and name not in tp.CHAT_FILE_TOOLS}
    assert set(tp.WRITE_KINDS) == writes
    assert tp.write_kind("create_tasks") == tp.write_kind("create_task") == tp.write_kind(
        "create_personal_task") == "task.create"
    assert tp.write_kind("set_reminder") != tp.write_kind("create_task")
    assert tp.write_kind("my_tasks_capture_from_mail") == "task.create"
    assert tp.write_kind("send_email") == "send_email", "no entry: its own kind"


# ── 3a. A pack tool that writes only a file of the chat ─────────────────────


def test_the_chat_file_tools_equal_the_projects_chat_file_writers() -> None:
    """``CHAT_FILE_TOOLS`` cannot drift. It equals ``CHAT_FILE_WRITERS`` of the
    Projects coverage fence, and the class A Projects tools that the risk
    registry does not mark read-only, and each one is a pack tool. A new tool
    that writes only a chat file must join both. Mutation: drop
    ``export_tasks`` from ``CHAT_FILE_TOOLS`` -> red."""
    import skill_projects
    from skill_projects import manifest as m

    from tests.unit.test_projects_chat_coverage import CHAT_FILE_WRITERS

    assert CHAT_FILE_WRITERS == tp.CHAT_FILE_TOOLS
    class_a_writes = {
        name for name in skill_projects.__all__
        if m.tool_class(name) == "A" and not ta.TOOL_ANNOTATIONS[name]["read_only"]}
    assert class_a_writes == tp.CHAT_FILE_TOOLS
    in_packs = {n for slug in sf.pack_slugs() for n in sf.SKILL_FAMILIES[slug]["tools"]}
    assert tp.CHAT_FILE_TOOLS <= in_packs


async def test_a_report_then_a_hand_off_stays_open(store, agents, monkeypatch) -> None:
    """On a Projects page, "show the status report" loads ``projects-reports``
    beside the core pack (PJP-2: the report tools left the plan pack). The
    reminders pack is out of the list, so the owner is not reached and the
    specialist stays. The model draws
    ``status_report``, then routes a structure step to ``call_agent``. The
    report wrote only a chat file, so the hand-off runs, and nothing says
    that the report "already did this work". Mutation: drop the
    ``CHAT_FILE_TOOLS`` skip in ``pack_write_refusal`` -> red."""
    ran = L._fake_run_agent(monkeypatch)
    fake_gateway(monkeypatch, _gateway)
    applied = await _apply_on(agents, "Show the status report", "projects",
                              (PROJ | {"projects-reports"}) - {"projects-reminders"})
    assert applied is not None and "projects-reports" in applied.record.slugs, "non-vacuity"
    assert PA not in applied.record.replaced
    assert ta.get_annotations("status_report")["read_only"] is False, "non-vacuity"
    with L._in_run(applied):
        report = await _tool(agents, "status_report").func(project_id="")
        out = await L.agent_tools.call_agent(PA, "Rename the status Doing to In progress")
    assert report != ti.PACK_CALL_REFUSED.format(tool="status_report"), "non-vacuity: it ran"
    assert not str(report).startswith("Not run"), report
    assert "ran" in out and ran == [PA]
    assert applied.record.wrote == {} and applied.record.handed == {PA}


# ── 4. One model step with both calls ───────────────────────────────────────


@pytest.mark.parametrize("write_first", [True, False], ids=["write-first", "hand-off-first"])
async def test_of_a_write_and_a_hand_off_in_one_step_exactly_one_runs(
    store, monkeypatch, write_first: bool,
) -> None:
    """MAF runs the calls of one model response at once (``asyncio.gather``).
    The check and the record have no await between them, so the call that
    starts first wins, and the other refuses. Mutation: put an await between
    the check and the record (record after ``_mark_pack_session``) -> both
    run -> red."""
    ran = L._fake_run_agent(monkeypatch)
    approve(monkeypatch)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open", lambda: True)
    calls = fake_gateway(monkeypatch, _gateway)
    agents = L._fresh()
    applied = await _held_projects(agents)
    make = _tool(agents, "create_personal_task")
    with L._in_run(applied):
        write = make.func(title="Confirm 250 boards")
        hand = L.agent_tools.call_agent(PA, "Make a task from the mail of Priya")
        if write_first:
            made, handed = await asyncio.gather(write, hand)
        else:
            handed, made = await asyncio.gather(hand, write)
    landed = len(_posts(calls))
    if write_first:
        assert landed == 1 and ran == [] and handed == _wrote("create_personal_task")
    else:
        assert landed == 0 and ran == [PA]
        assert made == tp.HANDED_WRITE_REFUSED.format(tool="create_personal_task")


# ── 5. Email and CRM parity ─────────────────────────────────────────────────


def _probe(name: str) -> Any:
    """A tool of a stub owner. Its own mark says it sends nothing off the
    platform, so no held build drops it. The OA-8i rule reads the risk
    registry by name, as ``child_may_hold`` does."""

    async def probe(email_id: str = "", query: str = "", deal_id: str = "") -> str:
        return f"{name} done"

    probe.__name__ = name
    probe.__tool_risk__ = dict(_READ_ONLY)  # type: ignore[attr-defined]
    return probe


def _owner_stub(monkeypatch, owner: str, names: tuple[str, ...]) -> None:
    stub = types.SimpleNamespace(_agent_tools=lambda: [_probe(n) for n in names])
    monkeypatch.setitem(ti._PACK_OWNER_MODULES, owner, stub)


@pytest.fixture
def email_owner(monkeypatch) -> None:
    """The email owner as probes. ``query_inbox`` keeps its real mark: no
    email tool says ``read_only=True`` (OA-9c). ``read_email`` is marked
    read-only here, to show that the mark decides and not the owner."""
    names = tuple(sf.SKILL_FAMILIES["email"]["tools"]) + tuple(sf.SKILL_FAMILIES["email-setup"]["tools"])
    _owner_stub(monkeypatch, EA, names)
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _name: frozenset())
    monkeypatch.setitem(ta.TOOL_ANNOTATIONS, "query_inbox", dict(_WRITE))
    monkeypatch.setitem(ta.TOOL_ANNOTATIONS, "read_email", dict(_READ_ONLY))
    for name in ("create_rule", "draft_reply"):
        monkeypatch.setitem(ta.TOOL_ANNOTATIONS, name, dict(_WRITE))


async def _email_only(agents: list[Any]) -> Any:
    """``email`` is held, and ``email-setup`` is off for the org, so the
    loader cannot reach the owner and the hand-off for setup work stays open
    (H-417). The specialist tool left with the pack."""
    applied = await _apply_on(agents, "check my inbox", "", frozenset({"email"}))
    assert applied is not None and applied.record.slugs == ("email",), "non-vacuity"
    assert EA not in applied.record.via_loader and EA in applied.record.replaced
    return applied


async def test_email_parity_the_setup_hand_off_stays_open_after_a_mail_read(
    store, agents, monkeypatch, email_owner,
) -> None:
    """OA-8i review, P1. "Find the newsletters in my inbox and make a rule
    that archives them": the model calls ``query_inbox`` from the pack, then
    hands the rule to the email assistant, as the email rules route it. No
    email tool says ``read_only=True``, so the read is recorded as a write.
    The email pack took the specialist tool away (the owner is in
    ``replaced``), so the hand-off carries only setup work that the run
    cannot hold, and it stays OPEN. A read-only mark records nothing.
    Mutation: drop the ``replaced`` check of ``PackRun.wrote_refusal`` -> the
    hand-off answers the refusal and no rule is made -> red."""
    ran = L._fake_run_agent(monkeypatch)
    applied = await _email_only(agents)
    reader, query = (_tool(agents, n) for n in ("read_email", "query_inbox"))
    with L._in_run(applied):
        await reader(email_id="m-1")
        assert applied.record.wrote == {} and tp.delegation_refusal(EA) is None
        await query(query="newsletters")
        assert applied.record.wrote == {EA: "query_inbox"}, "non-vacuity: a read counts"
        assert tp.delegation_refusal(EA) is None
        out = await L.agent_tools.call_agent(EA, "Make a rule that archives newsletters.")
    assert "ran" in out and ran == [EA]
    assert applied.record.handed == {EA}


async def test_email_parity_a_pack_call_after_a_setup_hand_off_still_runs(
    store, agents, monkeypatch, email_owner,
) -> None:
    """The reverse holds only while the specialist tool stays in the run. The
    email pack took that tool away, so the hand-off reached the owner only for
    setup work, as the rules route it. A mail call after it must run (OA-7i,
    acceptance 8). Mutation: drop the ``replaced`` check of
    ``PackRun.write_refusal`` -> the mail call refuses -> red."""
    ran = L._fake_run_agent(monkeypatch)
    applied = await _email_only(agents)
    with L._in_run(applied):
        out = await L.agent_tools.call_agent(EA, "Make a rule that files newsletters.")
        drafted = await _tool(agents, "draft_reply")(email_id="m-1")
    assert "ran" in out and ran == [EA] and drafted == "draft_reply done"
    assert applied.record.handed == {EA} and applied.record.wrote == {}


CRM_TOOLS = tuple(sf.SKILL_FAMILIES["crm-records"]["tools"])


@pytest.mark.parametrize(("words", "held"), [
    ("log a call on the deal", ("crm-records",)),
    ("log a call on the deal, then pause the web form", ("crm-records", "crm-forms")),
    ("log a call on the deal, then reply to the mail", ("email", "crm-records")),
    ("log a call on the deal, then add a task to the project", ("crm-records", "projects")),
])
async def test_crm_parity_the_write_is_recorded_and_the_pack_refusal_keeps_its_text(
    words: str, held: tuple[str, ...], store, agents, monkeypatch, email_owner,
) -> None:
    """A run that holds ``crm-records`` refuses the hand-off already, with mail
    or Projects beside it too. WF-6a (task 5905) gave the CRM assistant a second
    pack, ``crm-forms``, and for a time the hand-off opened while that pack was
    out, also after ``log_activity`` wrote. A write is recorded, and the older
    refusal keeps its text. A read records nothing. Mutations: put the OA-8i
    answer before the pack refusal in ``PackRun.refusal``, or empty
    ``CLOSES_WITH_ONE_PACK`` -> red."""
    _owner_stub(monkeypatch, CRM, (*CRM_TOOLS, *tp.PACKS["crm-forms"].tools))
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _name: frozenset())

    async def native() -> str:
        return "native"

    monkeypatch.setattr("acb_skills.crm_tools.crm_mode", native)
    monkeypatch.setitem(ta.TOOL_ANNOTATIONS, "get_pipeline", dict(_READ_ONLY))
    monkeypatch.setitem(ta.TOOL_ANNOTATIONS, "log_activity", dict(_WRITE))
    applied = await _apply_on(agents, words, "crm",
                              frozenset({"crm-records", "crm-forms", *held}))
    assert applied is not None
    assert applied.record.slugs == held, "non-vacuity"
    with L._in_run(applied):
        await _tool(agents, "get_pipeline")()
        assert applied.record.wrote == {}
        await _tool(agents, "log_activity")(deal_id="d-1")
        refused = tp.delegation_refusal(CRM)
        ran = L._fake_run_agent(monkeypatch)
        out = await L.agent_tools.call_agent(CRM, "Log the call, then pause the web form.")
    assert applied.record.wrote == {CRM: "log_activity"}
    assert refused == out == tp.PACKS["crm-records"].delegation_refusal
    assert ran == []


# ── 6. The order of the answers ─────────────────────────────────────────────


def _record(slugs: tuple[str, ...], via: tuple[str, ...] = ()) -> tp.PackRun:
    turn = tp.PackTurn(ORG, SESSION, tp._member_part(MEMBER), 1, (), "", True)
    return tp.PackRun.of(turn, tp.Choice((), {}, {}), [(s, False) for s in slugs], via_loader=via)


def test_an_older_refusal_keeps_its_text_and_the_new_one_only_adds() -> None:
    """Every answer of OA-7c and OA-7i stays as it was. Only where the old
    rule gives None may OA-8i refuse. Mutation: return the OA-8i answer first
    -> red."""
    full = _record(tp.owner_packs(PA))  # PJP-2: every pack, projects-reports too
    full.write_refusal(PA, "create_task")
    assert full.refusal(PA) == tp.PACKS["projects"].delegation_refusal
    reached = _record((), via=(PA,))
    reached.write_refusal(PA, "create_task")
    assert reached.refusal(PA) == tp.LOADER_HANDOFF_REFUSED.format(
        owner=PA, packs=", ".join(tp.owner_packs(PA)))
    some = _record(("projects",))
    assert some.refusal(PA) is None
    some.write_refusal(PA, "create_task")
    assert some.refusal(PA) == _wrote("create_task")
    assert some.refusal(EA) is None and some.refusal(CRM) is None


def test_an_ask_after_a_hand_off_ran_keeps_its_answer() -> None:
    """``call_agents_parallel`` asks the rule again after its branches ran, to
    frame each answer of the email owner. A hand-off that started must not
    read as refused then. Mutation: drop the ``handed`` check of
    ``wrote_refusal`` -> an answer of the email owner goes unframed -> red."""
    some = _record(("projects",))
    assert tp.delegation_refusal(PA, {tp.PACKS_KEY: some}, starts=True) is None
    assert some.handed == {PA}
    some.wrote[PA] = "create_task"  # a record that a fault could leave
    assert tp.delegation_refusal(PA, {tp.PACKS_KEY: some}) is None


def test_only_an_owner_of_a_pack_is_recorded_and_an_ask_records_nothing() -> None:
    """Mutation: record on every ask -> the plain ask records -> red."""
    some = _record(("projects",))
    assert tp.delegation_refusal(PA, {tp.PACKS_KEY: some}) is None
    assert some.handed == set()
    assert tp.delegation_refusal("web-researcher", {tp.PACKS_KEY: some}, starts=True) is None
    assert some.handed == set()


def test_the_texts_name_the_tool_and_no_other_assistant() -> None:
    """The house voice of the pack refusals: "Not run.", and no assistant
    named. Mutation: name the specialist in a text -> red."""
    for text in (tp.WROTE_HANDOFF_REFUSED, tp.LEGACY_WROTE_HANDOFF_REFUSED, tp.HANDED_WRITE_REFUSED,
                 tp.HANDED_FAILED_WRITE_REFUSED):
        assert text.startswith("Not run.") and "{tool}" in text
        filled = text.format(tool="create_task")
        for owner in (PA, EA, CRM, "projects_assistant", "email_assistant", "agent"):
            assert owner not in filled, (owner, filled)


# ── 7. Flag off ─────────────────────────────────────────────────────────────


async def test_with_no_record_nothing_is_refused_or_recorded(monkeypatch) -> None:
    """With ``TOOL_PACKS`` unset the executor binds no record (OA-7c), so the
    rule has nothing to read. A spawn child has no record either. Mutation:
    create a record when none is bound -> red."""
    ran = L._fake_run_agent(monkeypatch)
    assert tp.packs_on(ORG) == frozenset(), "the flag is off in a unit test"
    with L._tenant(), L._bound(**L._run_ctx()):
        assert tp.pack_write_refusal(PA, "create_task") is None
        assert tp.delegation_refusal(PA, starts=True) is None
        out = await L.agent_tools.call_agent(PA, "Make a task")
        assert tp.pack_write_refusal(PA, "create_task") is None
    assert ran == [PA] and "ran" in out
    assert tp.pack_write_refusal(PA, "create_task", {tp.PACKS_KEY: None}) is None
