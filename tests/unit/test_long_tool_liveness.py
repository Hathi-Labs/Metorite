"""SBX-20a (task 3981): a long user-tool call keeps the native run alive.

Spec: ``project-docs/specs/agent_sandbox.md`` §12.4 and §12.6, and
``project-docs/specs/chat_run_continuity.md`` §4.11 (the table of caps).

``build_tool`` can run quiet for 600 s of build, 900 s of first run and the
watcher. ``run_tool`` can run quiet for 900 s. The native idle watchdog stops
a turn after 600 s with a tool open (``orchestrator/watchdog.py``), and the
Tier 2 shim cuts an async tool at 300 s. Before this slice nothing in
``user_tool_build.py`` wrote to the run queue, and the shim held neither tool.

* ``test_beats_keep_a_long_tool_alive`` -- a quiet ``build_tool`` call that
  outlives the tool-open window does not trip the idle watchdog. The window
  and the beat are scaled down. No test sleeps for minutes.
* ``test_a_beat_is_never_relayed_or_kept`` -- the closed set of hold beats.
  A beat resets the wait, and no relay, fold or answer check keeps it.
* ``test_the_beat_stops_with_the_call`` and
  ``test_the_run_tool_beat_stops_with_the_call`` -- ok, fail and cancel.
* ``test_the_shim_does_not_cut_a_user_tool_call`` -- the Tier 2 shim.

The fake half of ``test_user_tool_build.py`` drives the real ``build_tool``
and ``run_tool`` here, on its fake broker and its fake stores.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_user_tool_build import (  # noqa: F401 -- fixtures, used by name
    BRIEF,
    GAP,
    INPUTS,
    STORED_PKG,
    chat,
    engine,
    package_files,
    passing,
    stored_tool,
    write_package,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The scaled beat and window. The beat is far under the window, as 60 s is
#: under 600 s.
BEAT_S = 0.05
WINDOW_S = 0.4


class _RunQueue(asyncio.Queue):
    """A run queue that counts its hold beats."""

    def __init__(self) -> None:
        super().__init__()
        self.beats = 0
        self.two = asyncio.Event()

    def put_nowait(self, item: Any) -> None:
        from acb_skills import progress_notice

        if isinstance(item, dict) and item.get("name") == progress_notice.HOLD_EVENT:
            self.beats += 1
            if self.beats >= 2:
                self.two.set()
        super().put_nowait(item)


@contextlib.contextmanager
def _run_queue(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Bind a run queue the way the native loop does, with a scaled beat."""
    from acb_skills import progress_notice
    from orchestrator import executor

    monkeypatch.setattr(progress_notice, "BEAT_EVERY_S", BEAT_S)
    queue = _RunQueue()
    token = executor._active_run_queue.set(queue)
    try:
        yield queue
    finally:
        executor._active_run_queue.reset(token)


async def _watch(task: asyncio.Future[Any], queue: asyncio.Queue[Any],
                 quiet_until: asyncio.Event) -> tuple[str, list[Any]]:
    """The wait of the native loop (``executor.run_agent_stream``) over one
    tool call: wake for the call or a queue event, with the tool-open budget
    of ``executor._WATCHDOG``. No event in the window is the stall that
    stops the turn. *quiet_until* is set once three windows passed."""
    from orchestrator import executor

    loop = asyncio.get_running_loop()
    began = loop.time()
    seen: list[Any] = []
    while True:
        window = executor._WATCHDOG.idle_timeout(hitl_pending=False, tools_open=1)
        get = asyncio.ensure_future(queue.get())
        done, _ = await asyncio.wait({task, get}, timeout=window,
                                     return_when=asyncio.FIRST_COMPLETED)
        if get not in done:
            get.cancel()
        if not done:
            task.cancel()
            with contextlib.suppress(BaseException):
                await task
            return "tripped", seen
        if get in done:
            seen.append(get.result())
        if loop.time() - began > 3 * window:
            quiet_until.set()
        if task in done:
            return "ok", seen


async def test_beats_keep_a_long_tool_alive(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done when 1. A quiet ``build_tool`` call lasts three tool-open
    windows. The idle watchdog never trips, and each event it reads is a
    hold beat, so the native loop shows nothing. The defaults keep the beat
    far under each idle budget.

    Mutation: drop ``hold_alive`` from ``build_tool`` -> tripped. Drop
    ``user_tool.held`` from ``_HOLD_BEATS`` -> red."""
    from acb_skills import progress_notice
    from orchestrator import executor
    from orchestrator.watchdog import WatchdogPolicy

    policy = WatchdogPolicy()
    assert policy.idle >= progress_notice.BEAT_EVERY_S * 2
    assert policy.tool_open > progress_notice.BEAT_EVERY_S
    monkeypatch.setattr(executor, "_WATCHDOG", WatchdogPolicy(tool_open=WINDOW_S))
    w = chat
    quiet_until = asyncio.Event()

    async def quiet_build(build: Any) -> None:
        # The build session says nothing for three windows, then passes.
        await asyncio.wait_for(quiet_until.wait(), 10)
        passing(w.broker)
        write_package(build.tool_data / "pkg", package_files())
        await build.run_smoke()

    w.script = quiet_build
    with _run_queue(monkeypatch) as queue:
        task = asyncio.ensure_future(w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS))
        state, seen = await asyncio.wait_for(_watch(task, queue, quiet_until), 20)
    assert state == "ok", "the idle watchdog stopped a quiet build_tool call"
    assert task.result().startswith("The tool of the gap"), task.result()
    assert len(seen) >= 3, seen
    assert all(executor._is_hold_beat(e) for e in seen), seen


def test_a_beat_is_never_relayed_or_kept() -> None:
    """Done when 2. The hold beats are a closed set of two names. A beat
    resets the native wait and shows nothing (``_is_hold_beat``). Each relay
    drops it (``_relayable``). It never releases the profile mark or saves a
    row (``_is_answer_event``). It holds no tool argument and no result.

    ``test_crm_answer_check_executor.py`` proves that each relay of a run
    queue calls ``_relayable``. Mutation: drop ``user_tool.held`` from
    ``_HOLD_BEATS`` -> red."""
    from acb_skills import answer_check, progress_notice
    from orchestrator import executor

    beats = {answer_check.HOLD_EVENT, progress_notice.HOLD_EVENT}
    assert beats == executor._HOLD_BEATS
    beat = {"type": "CUSTOM", "name": progress_notice.HOLD_EVENT, "value": {}}
    assert executor._is_hold_beat(beat)
    assert not executor._relayable(beat)
    assert not executor._is_answer_event(beat)
    # A closed set: a near name is no beat, and it stays output.
    near = {"type": "CUSTOM", "name": "user_tool.held.x", "value": {}}
    assert not executor._is_hold_beat(near)
    assert executor._relayable(near)
    assert not executor._is_hold_beat({"type": "TEXT_MESSAGE_CONTENT",
                                       "name": progress_notice.HOLD_EVENT})

    queue: asyncio.Queue[Any] = asyncio.Queue()
    progress_notice._put_beat(queue)
    assert queue.get_nowait() == beat


async def _beats_after(queue: _RunQueue) -> int:
    """The beats that come after the call ended, over five beat periods."""
    before = queue.beats
    await asyncio.sleep(5 * BEAT_S)
    return queue.beats - before


def _tasks_of_hold_alive() -> list[asyncio.Task[Any]]:
    return [t for t in asyncio.all_tasks()
            if not t.done() and getattr(t.get_coro(), "__qualname__", "").startswith(
                "hold_alive.")]


@pytest.mark.parametrize("path", ["ok", "fail", "cancel"])
async def test_the_beat_stops_with_the_call(
        chat: Any, path: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done when 3, ``build_tool``. Beats come while the call runs. After a
    pass, a fault or a cancel, no beat comes and no beat task is left.

    Mutation: start the beat with no stop in a ``finally`` -> red."""
    w = chat
    with _run_queue(monkeypatch) as queue:
        async def session(build: Any) -> None:
            await asyncio.wait_for(queue.two.wait(), 10)
            if path == "fail":
                raise RuntimeError("a model fault")
            if path == "cancel":
                await asyncio.sleep(3600)
            passing(w.broker)
            write_package(build.tool_data / "pkg", package_files())
            await build.run_smoke()

        w.script = session
        task = asyncio.ensure_future(w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS))
        if path == "cancel":
            await asyncio.wait_for(queue.two.wait(), 10)
            await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            told = await asyncio.wait_for(task, 20)
            want = "The tool of the gap" if path == "ok" else "The build of the gap"
            assert told.startswith(want), told
        assert queue.beats >= 2
        await asyncio.sleep(0)
        assert _tasks_of_hold_alive() == []
        assert await _beats_after(queue) == 0, path


@pytest.mark.parametrize("path", ["ok", "fail", "cancel"])
async def test_the_run_tool_beat_stops_with_the_call(
        stored_tool: Any, path: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done when 3, ``run_tool``: the same three exit paths."""
    from orchestrator import sandbox_broker as sb

    w = stored_tool
    ute = w.ute
    plain = w.broker.on_exec
    with _run_queue(monkeypatch) as queue:
        def run(command: str, env: Any) -> Any:
            if command != ute.RUN_COMMAND:
                return plain(command, env)

            async def quiet() -> Any:
                await asyncio.wait_for(queue.two.wait(), 10)
                if path == "cancel":
                    await asyncio.sleep(3600)
                if path == "fail":
                    return sb.ExecResult(1, "boom", 4, False, 0.1)
                return plain(command, env)
            return quiet()

        w.broker.on_exec = run
        task = asyncio.ensure_future(ute.run_tool(f"pkg:{STORED_PKG}", INPUTS))
        if path == "cancel":
            await asyncio.wait_for(queue.two.wait(), 10)
            await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            told = await asyncio.wait_for(task, 20)
            want = "The run of version 1" if path == "fail" else "Version 1 of the package"
            assert told.startswith(want), told
        assert queue.beats >= 2
        await asyncio.sleep(0)
        assert _tasks_of_hold_alive() == []
        assert await _beats_after(queue) == 0, path


async def test_the_shim_does_not_cut_a_user_tool_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """Done when 4. The Tier 2 shim bounds an async tool by
    ``_TOOL_EXECUTION_TIMEOUT``. ``build_tool`` and ``run_tool`` have their
    own deadlines, so the shim runs them with no bound of its own. Any other
    async tool is still cut. The shim calls ``_shim_call``, so the rule here
    is the rule of the shim.

    Mutation: drop ``build_tool`` or ``run_tool`` from ``_SHIM_LONG_TOOLS``,
    or call ``wait_for`` in the shim again -> red."""
    from orchestrator import executor

    monkeypatch.setattr(executor, "_TOOL_EXECUTION_TIMEOUT", 0.05)

    async def long_call() -> str:
        await asyncio.sleep(0.3)
        return "done"

    for name in ("build_tool", "run_tool"):
        assert name in executor._SHIM_LONG_TOOLS
        assert await executor._shim_call(long_call, name, (), {}) == "done", name
    with pytest.raises(TimeoutError):
        await executor._shim_call(long_call, "web_lookup", (), {})

    src = (REPO_ROOT / "apps/services/orchestrator/orchestrator/executor.py").read_text(
        encoding="utf-8")
    shim = next(n for n in ast.walk(ast.parse(src))
                if isinstance(n, ast.FunctionDef) and n.name == "_make_tool_shim")
    calls = {getattr(c.func, "id", None) or getattr(c.func, "attr", None)
             for c in ast.walk(shim) if isinstance(c, ast.Call)}
    assert "_shim_call" in calls
    # The one bound of the first call is in _shim_call. The shim keeps its
    # one wait_for for the retry after a dependency install.
    waits = [c for c in ast.walk(shim) if isinstance(c, ast.Call)
             and getattr(c.func, "attr", None) == "wait_for"]
    assert len(waits) == 1, "the shim bounds the first call outside _shim_call"


async def test_the_beat_stops_at_its_ceiling(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review P2 of SBX-20a. A beat that never stops would hide a stuck await
    that no step deadline covers. With a ceiling, the beats stop and the idle
    watchdog works again.

    Mutation: drop the ceiling check in ``hold_alive`` -> red."""
    from acb_skills import progress_notice

    with _run_queue(monkeypatch) as queue:
        monkeypatch.setattr(progress_notice, "BEAT_EVERY_S", 0.02)
        async with progress_notice.hold_alive(0.1):
            await asyncio.sleep(0.5)
            seen = queue.beats
        assert 1 <= seen <= 6, seen
        await asyncio.sleep(0.2)
        assert queue.beats == seen


def test_the_ceiling_covers_the_budgets() -> None:
    """The ceiling of a build is more than the build, the first run and the
    watcher together. A run has more than its own 900 s."""
    from acb_skills import sandbox_held, user_tool_build as ub

    assert ub._beat_ceiling(build=False) > ub.RUN_BUDGET_S
    assert ub._beat_ceiling(build=True) > (
        600 + ub.RUN_BUDGET_S + sandbox_held.RESULTS_GRACE_S)
