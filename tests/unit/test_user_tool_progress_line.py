"""SBX-F28, the backend half: the progress-line contract (SBX-21a, task 3982).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.11, decisions 3 (the
writer), 4, 5 and 6, and the fold. Done-when 1 to 8. The client half
(``src/lib/quietStep.test.ts``) is SBX-21c, and the step filter of the
executor is SBX-21b.

What this proves, behind ``USER_TOOL_INLINE_ORGS`` (default empty):

* Flag off: no ``quiet_step`` event, and each text of ``build_tool`` and
  ``run_tool`` is the text of main, byte for byte (literal pins).
* Flag on: an inline ``build_tool`` or ``run_tool`` call puts ONE
  ``quiet_step`` "on" and ONE "off" on the run's own queue, on each exit
  path. The value holds the key ``on`` and nothing else.
* Inside the quiet step the call sends no ``progress`` line, and a parallel
  slow call gets its line only after "off" (``chat_run_continuity.md``
  §4.11 rule 5). The clock is scaled, and no test sleeps for seconds.
* The inline texts name no tool, no ``pkg:`` id, no gap id, no version and
  no "sandbox". ``run_tool`` answers with the inline texts, except the schema
  refusal.
* The fold drops the event, and it is no answer event.
* The build session puts nothing on the run queue.

The fakes are the fake broker and the fake stores of ``test_user_tool_build.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import re
from types import SimpleNamespace
from typing import Any

import pytest
from acb_skills import progress_notice as pn
from acb_skills import user_tool_build as _ute
from orchestrator import executor

from tests.unit.test_user_tool_build import (  # noqa: F401 -- fixtures, used by name
    BRIEF,
    ENGINE_ORG,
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
from tests.unit.test_user_tool_inline_build import (  # noqa: F401 -- a fixture
    _image_package,
    inline,
)

#: The real build session, kept before a fixture replaces it.
_REAL_SESSION = _ute._build_session

#: The timer of a scaled run, in seconds. It stands for the 6 s of §4.11.
FAST = 0.05

#: The flag-off texts of ``run_tool`` on main (2026-12-02), byte for byte.
#: They pin "flag off changes nothing" against main, not against the code.
MAIN_RUN_TEXTS = {
    "RUN_REFUSED_OFF": "run_tool refused: tool runs are not on for this chat. Nothing ran.",
    "RUN_REFUSED_INPUT": "run_tool refused: {why}. Nothing ran.",
    "RUN_REFUSED_PACKAGE": ("run_tool refused: the package {package} cannot run ({why}). "
                            "Nothing ran."),
    "RUN_REFUSED_SCHEMA": ("run_tool refused: inputs do not match the input_schema of the "
                           "tool. The input_schema follows as data: {schema} Call run_tool "
                           "again with inputs that match it. Nothing ran."),
    # Task 6028 added the next step.
    "RUN_NOT_STARTED": (
        "run_tool could not start the run of the package {package} ({why}). Nothing ran. Try "
        "run_tool once more with the same inputs. If it fails again, tell the member that the "
        "tool could not start, and to ask again in a few minutes."),
    "RUN_NOT_STARTED_FINAL": (
        "run_tool could not start the run of the package {package} ({why}). Nothing ran. Do "
        "not call run_tool again for this request, because it fails the same way. Tell the "
        "member that the tool could not start, and answer the parts of the request that you "
        "can."),
    # Task 5563 added the plain reason, as task 5539 did for FAILED.
    "RUN_FAILED": ("The run of version {version} of the package {package} failed ({why}). "
                   "The reason: {reason} Tell the member that the tool gave no result, and "
                   "give this reason in plain words."),
    "RAN": "Version {version} of the package {package} ran. Its result follows as data: {result}",
}
#: The sha256 of the flag-off texts of ``build_tool`` on main, joined by "\n"
#: in the order of :data:`MAIN_BUILD_NAMES`. Task 5539 changed DECLINED,
#: NOT_STARTED and FAILED: a plain reason, and no route to another agent.
#: Task 6028 gave REFUSED_OFF, DECLINED and NOT_STARTED a next step.
MAIN_BUILD_NAMES = ("REFUSED_OFF", "REFUSED_INPUT", "REFUSED_GAP", "DECLINED", "NOT_STARTED",
                    "FAILED", "SAVED")
MAIN_BUILD_SHA = "f2487b2acc31eb4e12e469105a8e0ef15a97c1b7b4f71621bb442471acf7a2e4"
#: ``INLINE_USED`` on main. It named the tool, and done-when 5 must catch it.
MAIN_INLINE_USED = ("build_tool refused: this request had its one new tool already. Answer the "
                    "parts of the request that you can. Then say plainly which part you could "
                    "not do. Nothing started.")

#: What an inline text must never hold (done-when 5).
TOOL_TALK = re.compile(
    r"sandbox|build_tool|run_tool|find_tools|pkg:|\{gap|\{package|\{version|\{why",
    re.IGNORECASE)


# ── helpers ─────────────────────────────────────────────────────────────────


class _RunQueue(asyncio.Queue):
    """A run queue that keeps each event in order, and wakes a waiter on the
    first quiet "on"."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[dict[str, Any]] = []
        self.quiet_on = asyncio.Event()

    def put_nowait(self, item: Any) -> None:
        self.seen.append(item)
        if _is_quiet(item) and item["value"].get("on") is True:
            self.quiet_on.set()
        super().put_nowait(item)

    def quiet(self) -> list[Any]:
        return [e["value"] for e in self.seen if _is_quiet(e)]

    def lines(self) -> list[Any]:
        return [e for e in self.seen if e.get("name") == pn.EVENT]


def _is_quiet(item: Any) -> bool:
    return isinstance(item, dict) and item.get("type") == "CUSTOM" and \
        item.get("name") == pn.QUIET_EVENT


@contextlib.contextmanager
def _bound(queue: asyncio.Queue[Any]) -> Any:
    """Bind *queue* as the run's own queue, as the native loop does."""
    token = executor._active_run_queue.set(queue)
    try:
        yield queue
    finally:
        executor._active_run_queue.reset(token)


@pytest.fixture
def stored_inline(stored_tool: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """``stored_tool`` with ``USER_TOOL_INLINE_ORGS`` naming the bound org."""
    monkeypatch.setattr(stored_tool.engine.settings, "user_tool_inline_orgs", ENGINE_ORG)
    return stored_tool


def _hang_run(w: Any, path: str) -> asyncio.Event:
    """Set the run command of *w* to the exit path *path*. The event is set
    when the run command starts."""
    from orchestrator import sandbox_broker as sb

    plain = w.broker.on_exec
    started = asyncio.Event()

    def run(command: str, env: Any) -> Any:
        if command != w.ute.RUN_COMMAND:
            return plain(command, env)
        started.set()
        if path == "fail":
            return sb.ExecResult(1, "boom", 4, False, 0.1)
        if path == "cancel":
            async def hang() -> Any:
                await asyncio.sleep(3600)
            return hang()
        return plain(command, env)

    w.broker.on_exec = run
    return started


def _start_fault(w: Any, monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    """The box that fails for the paths ``busy``, ``unavailable`` and ``refused``."""
    from orchestrator import sandbox_broker as sb

    exc = {"busy": sb.SandboxBusy, "unavailable": sb.SandboxUnavailable, "refused": sb.SandboxRefused}.get(path)
    if exc is None:
        return

    async def fault() -> Any:
        raise exc(path)

    monkeypatch.setattr(w.broker, "acquire_tool", fault)


async def _drive(call: Any, queue: _RunQueue, path: str) -> str | None:
    """Run *call*. For ``cancel``, cancel it once the quiet step is on."""
    task = asyncio.ensure_future(call)
    if path != "cancel":
        return await asyncio.wait_for(task, 20)
    await asyncio.wait_for(queue.quiet_on.wait(), 10)
    await asyncio.sleep(FAST)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    return None


# ── done-when 1: flag off ───────────────────────────────────────────────────


async def test_flag_off_sends_no_quiet_step(
        stored_tool: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done-when 1 (decision 1). With the flag off, a ``build_tool`` call and
    a ``run_tool`` call put no ``quiet_step`` event on the run queue, and
    their texts are the texts of main. The texts of both tools are pinned
    against main, byte for byte.

    Mutation: wrap the body in ``quiet_step`` with no ``inline`` check -> red."""
    from acb_common.tool_refusals import data

    w = stored_tool
    ute = w.ute
    assert getattr(w.engine.settings, "user_tool_inline_orgs", None) == ""
    joined = "\n".join(getattr(ute, n) for n in MAIN_BUILD_NAMES)
    assert hashlib.sha256(joined.encode()).hexdigest() == MAIN_BUILD_SHA
    for name, text in MAIN_RUN_TEXTS.items():
        assert getattr(ute, name) == text, name
    with _bound(_RunQueue()) as queue:
        built = await ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
        ran = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS)
    assert built.startswith("The tool of the gap") and len(w.cards) == 1, built
    assert ran == MAIN_RUN_TEXTS["RAN"].format(version=1, package=STORED_PKG,
                                               result=data('{"pages": 2}')), ran
    assert queue.quiet() == []
    assert all(e.get("name") == pn.HOLD_EVENT for e in queue.seen), queue.seen


# ── done-when 2 and 3: one on, one off, and no text ─────────────────────────


@pytest.mark.parametrize("path", ["ok", "fail", "busy", "refused", "cancel"])
async def test_one_quiet_step_on_and_off_build_tool(
        inline: Any, path: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done-when 2, ``build_tool``. An inline call puts ONE "on" and ONE "off"
    on the run's own queue, on each exit path: a pass, a failed build, a busy
    box, a refusal and a cancel. Nothing follows the "off".

    Mutations: drop the "off" from the ``finally`` of ``quiet_step``, or drop
    the wrap in ``build_tool`` -> red."""
    w = inline
    hold = asyncio.Event()

    async def script(build: Any) -> None:
        w.builds.append(build)
        if path == "fail":
            raise RuntimeError("a model fault")
        if path == "cancel":
            await hold.wait()
        write_package(build.tool_data / "pkg", w.files)
        await build.run_smoke()

    w.script = script
    _start_fault(w, monkeypatch, path)
    with _bound(_RunQueue()) as queue:
        told = await _drive(w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS), queue, path)
        await asyncio.sleep(0)
    want = {"ok": "You have the result", "fail": w.ute.FAILED_INLINE,
            "busy": w.ute.NOT_STARTED_INLINE, "refused": w.ute.REFUSED_INLINE}.get(path)
    if want is not None:
        assert told is not None and told.startswith(want), told
    assert queue.quiet() == [{"on": True}, {"on": False}], queue.seen
    assert _is_quiet(queue.seen[-1]), "nothing follows the off"


@pytest.mark.parametrize("path", ["ok", "fail", "busy", "refused", "cancel"])
async def test_one_quiet_step_on_and_off_run_tool(
        stored_inline: Any, path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 2, ``run_tool`` (decision 6, the silent reuse). The same
    five exit paths of an inline run give ONE "on" and ONE "off".

    Mutations: drop the "off" from the ``finally`` of ``quiet_step``, or drop
    the wrap in ``run_tool`` -> red."""
    w = stored_inline
    _hang_run(w, path)
    _start_fault(w, monkeypatch, path)
    with _bound(_RunQueue()) as queue:
        told = await _drive(w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS), queue, path)
        await asyncio.sleep(0)
    want = {"ok": "You have the result", "fail": w.ute.RUN_FAILED_INLINE,
            "busy": w.ute.NOT_STARTED_INLINE, "refused": w.ute.REFUSED_INLINE}.get(path)
    if want is not None:
        assert told is not None and told.startswith(want), told
    assert queue.quiet() == [{"on": True}, {"on": False}], queue.seen
    assert _is_quiet(queue.seen[-1]), "nothing follows the off"


async def test_quiet_step_holds_no_text(inline: Any) -> None:  # noqa: F811
    """Done-when 3 (decision 3). Each ``quiet_step`` event is a ``CUSTOM``
    event whose value keys are exactly ``{"on"}``, with a bool. No tool name,
    no argument and no result goes in it. With no run queue, the step does
    nothing and the block still runs.

    Mutation: put a ``text`` or a ``tool`` key in the value -> red."""
    with _bound(_RunQueue()) as queue:
        await inline.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
        async with pn.quiet_step():
            pass
    events = [e for e in queue.seen if _is_quiet(e)]
    assert len(events) == 4, queue.seen
    for event in events:
        assert set(event) == {"type", "name", "value"}, event
        assert set(event["value"]) == {"on"} and isinstance(event["value"]["on"], bool), event
    ran: list[str] = []
    async with pn.quiet_step():  # no run queue: nothing, and no fault
        ran.append("x")
    assert ran == ["x"]


async def test_overlapping_quiet_steps_send_one_on_and_one_off() -> None:
    """Review P2 of SBX-21a. The event marks the run, not the call: the first of
    two overlapping steps sends ``on``, the last one sends ``off``, so a client
    with one boolean stays right. A later step on the same queue starts again.

    Mutation: send ``on`` and ``off`` for each step -> the exact list is red."""
    with _bound(_RunQueue()) as queue:
        a, b = pn.quiet_step(), pn.quiet_step()
        await a.__aenter__()
        await b.__aenter__()
        await a.__aexit__(None, None, None)
        assert [e["value"]["on"] for e in queue.seen if _is_quiet(e)] == [True], (
            "the first off waits while a step still runs")
        await b.__aexit__(None, None, None)
        assert [e["value"]["on"] for e in queue.seen if _is_quiet(e)] == [True, False]
        async with pn.quiet_step():
            pass
    assert [e["value"]["on"] for e in queue.seen if _is_quiet(e)] == [
        True, False, True, False]


# ── done-when 4: no second line ─────────────────────────────────────────────


def _context(name: str, call_id: str, *, read: bool = False) -> Any:
    def fn() -> None:
        return None

    fn.__name__ = name
    if read:
        fn.__tool_risk__ = {"read_only": True}  # type: ignore[attr-defined]
    return SimpleNamespace(function=fn, metadata={"call_id": call_id})


async def test_no_progress_line_during_quiet_step(
        inline: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done-when 4 (decision 4, §4.11 rule 5). With ``CHAT_PROGRESS_NOTICE_ORGS``
    on, the timer of §4.11 wraps an inline ``build_tool`` call that runs far
    past the timer (scaled: the timer is ``FAST``, the build eight times
    that). The call sends no ``progress`` event. A parallel slow read that
    starts inside the quiet step gets its ONE line only after "off".

    Mutations: drop the timer stop of ``_quiet_start`` -> the build gets a
    line. Drop the place of ``_quiet_start`` -> the read shows during the
    step. Drop ``_promote`` from ``_quiet_end`` -> the read never shows."""
    w = inline
    monkeypatch.setattr(w.engine.settings, "chat_progress_notice_orgs", ENGINE_ORG)
    build_done = asyncio.Event()

    async def script(build: Any) -> None:
        await asyncio.sleep(FAST * 8)
        write_package(build.tool_data / "pkg", w.files)
        await build.run_smoke()

    w.script = script
    timer = pn.ProgressNotice(after_s=FAST)

    async def build_call() -> None:
        async def call_next() -> None:
            await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
            build_done.set()
        await timer.process(_context("build_tool", "c-build"), call_next)

    async def read_call(queue: _RunQueue) -> None:
        await asyncio.wait_for(queue.quiet_on.wait(), 10)

        async def call_next() -> None:
            await asyncio.wait_for(build_done.wait(), 10)
            await asyncio.sleep(FAST * 4)
        await timer.process(_context("slow_read", "c-read", read=True), call_next)

    with _bound(_RunQueue()) as queue:
        await asyncio.wait_for(asyncio.gather(build_call(), read_call(queue)), 20)
    names = [(e.get("name"), e["value"].get("on", e["value"].get("text")),
              e["value"].get("tool_call_id")) for e in queue.seen
             if e.get("name") in (pn.EVENT, pn.QUIET_EVENT)]
    on = names.index((pn.QUIET_EVENT, True, None))
    off = names.index((pn.QUIET_EVENT, False, None))
    lines = [n for n in names if n[0] == pn.EVENT and n[1]]
    assert all(n[2] != "c-build" for n in names if n[0] == pn.EVENT), names
    assert lines == [(pn.EVENT, pn.LONG_READ_TEXT, "c-read")], names
    assert on < off < names.index(lines[0]), names
    assert names[-1] == (pn.EVENT, "", "c-read"), "the read clears its own line"


async def test_a_quiet_step_alone_sends_no_progress_event(
        inline: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done-when 4, the single call. An inline call under the timer, past the
    timer, sends no ``progress`` event at all, not even a clear.

    Mutation: drop the timer stop of ``_quiet_start`` -> red."""
    w = inline
    monkeypatch.setattr(w.engine.settings, "chat_progress_notice_orgs", ENGINE_ORG)

    async def script(build: Any) -> None:
        await asyncio.sleep(FAST * 6)
        write_package(build.tool_data / "pkg", w.files)
        await build.run_smoke()

    w.script = script
    timer = pn.ProgressNotice(after_s=FAST)

    async def call_next() -> None:
        await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
        await asyncio.sleep(FAST * 3)  # past the timer again, after "off"

    with _bound(_RunQueue()) as queue:
        await asyncio.wait_for(timer.process(_context("build_tool", "c-build"), call_next), 20)
    assert queue.lines() == [], queue.lines()
    assert queue.quiet() == [{"on": True}, {"on": False}]


# ── done-when 5 and 6: the texts ────────────────────────────────────────────


def test_inline_texts_name_no_tool() -> None:
    """Done-when 5 (decision 5). No inline text names a tool, a ``pkg:`` id,
    a gap id, a version or "sandbox", and none takes such a format field.
    ``INLINE_USED`` lost its "build_tool refused:" prefix. The sentences that
    name the tool to call stay as they are.

    Mutation: the ``INLINE_USED`` of main -> red (the regex catches it)."""
    from orchestrator import tool_gap_path as tgp

    ute = _ute
    assert len(ute.INLINE_TEXTS) == 7
    for text in (ute.SAVED_INLINE, ute.FAILED_INLINE, ute.NOT_STARTED_INLINE,
                 ute.REFUSED_INLINE, ute.INLINE_USED, ute.RAN_INLINE, ute.RUN_FAILED_INLINE):
        assert text in ute.INLINE_TEXTS
    for text in ute.INLINE_TEXTS:
        assert not TOOL_TALK.search(text), text
    assert TOOL_TALK.search(MAIN_INLINE_USED), "the scan catches the text of main"
    assert ute.RAN_INLINE == ute.SAVED_INLINE and ute.RUN_FAILED_INLINE == ute.FAILED_INLINE
    assert "build_tool" in tgp.SAY_BUILD and "run_tool" in tgp.SAY_RUN
    assert ute.REFUSED_GAP.startswith("build_tool refused:")


@pytest.mark.parametrize("case", ["ran", "failed", "busy", "unavailable", "refused", "schema",
                                  "repair_busy"])
async def test_inline_run_tool_texts(
        stored_inline: Any, case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 6 (decisions 5 and 6). With the flag on, ``run_tool``
    answers ``RAN_INLINE`` with the result as data, ``RUN_FAILED_INLINE``,
    ``NOT_STARTED_INLINE`` for a busy box and ``REFUSED_INLINE`` for each
    refusal. The schema refusal stays ``RUN_REFUSED_SCHEMA``, because the
    model needs it to try again. No answer but the schema one names a tool,
    the package or "sandbox".

    SBX-12a (§12.12): *repair_busy* is a failed run whose repair finds the
    sandbox busy. Its answer is ``NOT_STARTED_INLINE``, never ``REPAIR_BUSY``.

    Mutation: answer RAN, RUN_FAILED or RUN_NOT_STARTED with the flag on, or
    REPAIR_BUSY for an inline repair -> red."""
    import json

    from acb_common.tool_refusals import data

    w = stored_inline
    ute = w.ute
    if case in ("failed", "repair_busy"):
        _hang_run(w, "fail")
    _start_fault(w, monkeypatch, case if case in ("busy", "unavailable") else "")
    if case == "repair_busy":
        from orchestrator import sandbox_broker as sb

        monkeypatch.setattr(w.engine.settings, "user_tool_repairs_per_run", 1)
        real_acquire = w.broker.acquire_tool
        acquired: list[int] = []

        async def busy_second() -> Any:
            acquired.append(1)
            if len(acquired) > 1:
                raise sb.SandboxBusy("the org has its one tools sandbox")
            return await real_acquire()

        monkeypatch.setattr(w.broker, "acquire_tool", busy_second)
    if case == "refused":
        # Each refusal of the call: a bad id, a large input, a paused or
        # missing package, the gate off, and a box that refuses.
        told_all = [
            await ute.run_tool("pkg:not-a-uuid", INPUTS),
            await ute.run_tool(f"pkg:{STORED_PKG}", {"n": 3, "pad": "x" * ute.INPUTS_MAX_BYTES}),
            await ute.run_tool("pkg:00000000-0000-4000-8000-0000000009ff", INPUTS),
        ]
        w.stored = dataclass_replace(w.stored, paused=True)
        told_all.append(await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS))
        w.stored = dataclass_replace(w.stored, paused=False, files=None, files_sha256=None)
        told_all.append(await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS))
        _store_reset(w)
        monkeypatch.setattr(w.engine.settings, "sandbox_door_orgs", "other-org")
        told_all.append(await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS))
        monkeypatch.setattr(w.engine.settings, "sandbox_door_orgs", ENGINE_ORG)
        _start_fault(w, monkeypatch, "refused")
        told_all.append(await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS))
        assert told_all == [ute.REFUSED_INLINE] * 7, told_all
        return
    inputs = {"n": "three"} if case == "schema" else INPUTS
    told = await ute.run_tool(f"pkg:{STORED_PKG}", inputs)
    want = {
        "ran": ute.RAN_INLINE.format(result=data('{"pages": 2}')),
        "failed": ute.RUN_FAILED_INLINE,
        "busy": ute.NOT_STARTED_INLINE,
        "unavailable": ute.NOT_STARTED_INLINE,
        "repair_busy": ute.NOT_STARTED_INLINE,
        "schema": ute.RUN_REFUSED_SCHEMA.format(
            schema=ute._schema_text(json.loads(package_files()["tool.json"])["input_schema"])),
    }[case]
    assert told == want, told
    if case == "repair_busy":
        assert len(w.cards) == 1, "the repair asked, and then the sandbox was busy"
        assert ute.REPAIR_BUSY.split(",")[0] not in told
    if case != "schema":
        assert not TOOL_TALK.search(told) and STORED_PKG not in told, told


def dataclass_replace(row: Any, **over: Any) -> Any:
    import dataclasses

    return dataclasses.replace(row, **over)


def _store_reset(w: Any) -> None:
    from gateway.studio import packages_store

    files = dict(w.stored.files or {}) or {k: v.decode() if isinstance(v, bytes) else v
                                         for k, v in package_files().items()}
    w.stored = dataclass_replace(w.stored, paused=False, files=files,
                                 files_sha256=packages_store.check_files(files)[1])


@pytest.mark.parametrize("case", ["ran", "failed", "busy", "unavailable", "refused", "schema"])
async def test_flag_off_run_tool_texts_unchanged(
        stored_tool: Any, case: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done-when 6, flag off. Each answer of ``run_tool`` is the text of main,
    from the literal pins of :data:`MAIN_RUN_TEXTS`, not from the module.

    Mutation: answer an inline text with the flag off -> red."""
    import json

    from acb_common.tool_refusals import data

    w = stored_tool
    ute = w.ute
    if case == "failed":
        _hang_run(w, "fail")
    _start_fault(w, monkeypatch, case if case in ("busy", "unavailable", "refused") else "")
    inputs = {"n": "three"} if case == "schema" else INPUTS
    told = await ute.run_tool(f"pkg:{STORED_PKG}", inputs)
    t = MAIN_RUN_TEXTS
    if case == "failed":
        prefix = t["RUN_FAILED"].split("{why}")[0].format(version=1, package=STORED_PKG)
        assert told.startswith(prefix), told
        assert t["RUN_FAILED"].split("{why}")[1].split("{reason}")[0] in told, told
        assert told.endswith(t["RUN_FAILED"].split("{reason}")[1]), told
        return
    want = {
        "ran": t["RAN"].format(version=1, package=STORED_PKG, result=data('{"pages": 2}')),
        "busy": t["RUN_NOT_STARTED"].format(package=STORED_PKG, why="SandboxBusy"),
        "unavailable": t["RUN_NOT_STARTED"].format(package=STORED_PKG, why="SandboxUnavailable"),
        "refused": t["RUN_NOT_STARTED_FINAL"].format(package=STORED_PKG, why="SandboxRefused"),
        "schema": t["RUN_REFUSED_SCHEMA"].format(
            schema=ute._schema_text(json.loads(package_files()["tool.json"])["input_schema"])),
    }[case]
    assert told == want, told


# ── done-when 7: the fold ───────────────────────────────────────────────────


def test_fold_drops_quiet_step() -> None:
    """Done-when 7. The gateway fold never keeps a ``quiet_step`` event, so a
    stored chat never holds it, and a run that sent only quiet events saves
    no row. ``executor._is_answer_event`` is False for it.

    Mutations: drop ``quiet_step`` from the fold's drop list, or from the
    names of ``_is_answer_event`` -> red."""
    from gateway.chat_fold import fold_run_events

    on = pn._quiet_event(True)
    off = pn._quiet_event(False)
    assert on == {"type": "CUSTOM", "name": "quiet_step", "value": {"on": True}}
    assert executor._is_answer_event(on) is False
    assert executor._is_answer_event(off) is False
    folded = fold_run_events([
        on, {"type": "TEXT_MESSAGE_CONTENT", "messageId": "m", "delta": "3 leads."}, off,
    ])
    assert folded is not None and folded["custom_events"] == []
    assert fold_run_events([on, off]) is None
    # A near name is not the closed event, and the fold keeps it as before.
    near = {"type": "CUSTOM", "name": "quiet_step.x", "value": {"on": True}}
    assert executor._is_answer_event(near) is True


# ── done-when 8: the build session ──────────────────────────────────────────


async def test_build_session_puts_nothing_on_the_run_queue(
        inline: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Done-when 8. The REAL build session (the harness agent, its tools and
    its pin) runs inside an inline ``build_tool`` call, on a scripted model.
    Only hold beats and the two quiet events reach the run's own queue. The
    session agent writes no row, no line and no card to the chat.

    Mutation: let a session tool put a CUSTOM event on the run queue -> red."""
    from orchestrator import code_session

    from tests.unit.test_progress_notice import ScriptedClient

    w = inline
    monkeypatch.setattr(w.ute, "_build_session", _REAL_SESSION)
    script = [("calls", [("run_command", {"command": "prep", "timeout_s": 5})]),
              ("calls", [("smoke_test", {})]),
              ("text", "Done.")]
    clients: list[Any] = []

    def client(model: str, **kw: Any) -> Any:
        clients.append(ScriptedClient(list(script)))
        return clients[-1]

    monkeypatch.setattr(code_session, "harness_client", client)
    plain = w.broker.on_exec

    def run(command: str, env: Any) -> Any:
        if command == "prep":
            write_package(w.broker.tool_data / "pkg", w.files)
            return None
        return plain(command, env)

    w.broker.on_exec = run
    with _bound(_RunQueue()) as queue:
        told = await asyncio.wait_for(w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS), 30)
    assert told.startswith("You have the result"), told
    assert clients and clients[0].n >= 2, "the session ran its tools"
    assert any(c[0] == "exec" and c[1] == "prep" for c in w.broker.calls)
    names = {e.get("name") for e in queue.seen}
    assert names <= {pn.HOLD_EVENT, pn.QUIET_EVENT}, queue.seen
    assert queue.quiet() == [{"on": True}, {"on": False}]
