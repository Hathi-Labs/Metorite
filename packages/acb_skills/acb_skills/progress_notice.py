"""One progress line while a slow tool runs (HRD-6, task 2985).

Spec: ``project-docs/specs/chat_failure_modes.md`` §4 row B6 and §6 HRD-6,
and ``chat_run_continuity.md`` §4.11.

The owner's rule (2026-11-13): a large read can take minutes, so the member
hears that it takes a while, and that they should wait. Before this module a
slow tool ran with no word, or it failed.

Rules that bind:

1. **One seam, one channel.** :func:`emit_progress` is the one writer. On the
   web chat it puts ONE ``CUSTOM`` event named :data:`EVENT` on the run's own
   queue (``executor.resolve_run_queue``), the channel that ``show_in_app``
   and ``emit_frontend_tool`` use. The same event with an empty ``text`` takes
   the line away. On WhatsApp the line goes as the channel's early message
   (``whatsapp_ui.WhatsAppRun.notify``), at most once in a reply, and
   :func:`settle_channel` lets it land before the answer goes. No other
   channel gets a line, and this module builds none.
2. **A timer on each tool call.** :class:`ProgressNotice` is a per-run
   function middleware. It starts a timer when a call starts. A call that has
   not returned after :data:`NOTICE_AFTER_S` gets :data:`LONG_READ_TEXT` when
   its tool is marked read-only, and :data:`SLOW_STEP_TEXT` when it is not.
   The end of the call cancels the timer, and takes its line away.
3. **At most one line for each call.** A tool may send its own line first
   with :func:`emit_progress`. The timer then sends nothing for that call.
4. **Parallel calls do not stack lines.** While the line of one call shows,
   the line of a parallel call waits. When the showing line goes, the oldest
   call that waits and still runs gets its line, once. A call that ends while
   it waits gets none. The marks live on the run's queue, as the mark of
   ``show_in_app`` does, so they die with the turn.
5. **A card is the sign of a wait for the member.** The delegation tools and
   the tools that wait for the member get no timer. A tool that shows a card
   in its body (``ask_tools.request_confirmation``, ``ask_questions``) calls
   :func:`member_wait`: its timer stops, its line goes, and the call gets no
   second line after the answer.
6. **Dark.** ``CHAT_PROGRESS_NOTICE_ORGS`` (a comma list of organization ids,
   or ``*``) opens it for an org. Empty is the default. Then
   ``orchestrator._tool_injection._apply_progress_notice`` attaches nothing,
   :func:`emit_progress` sends nothing, :func:`member_wait` finds no call, and
   :func:`settle_channel` finds no task. So no run sends a byte that it did
   not send before. The org is the bound tenant of the run, never request
   input (R5).
7. **A beat keeps a long user-tool call alive (SBX-20a, task 3981).**
   ``build_tool`` and ``run_tool`` run quiet for many minutes, longer than
   the idle watchdog of a native run allows. :func:`hold_alive` puts one
   ``CUSTOM`` event named :data:`HOLD_EVENT` on the run's own queue each
   :data:`BEAT_EVERY_S` while the call runs, and it stops on each exit path.
   A beat is no line. ``orchestrator.executor._is_hold_beat`` accepts it, so
   the native loop resets its wait and shows nothing, and each relay drops
   it (``_relayable``). No flag gates it, because no byte reaches the member.
8. **The quiet step of an inline user-tool call (SBX-21a, task 3982).**
   :func:`quiet_step` is the one writer of the closed ``CUSTOM`` event
   :data:`QUIET_EVENT`. Its value is ``{"on": true}`` or ``{"on": false}``,
   and no other key. The client draws its own fixed words for it, and never
   a server string. ``build_tool`` and ``run_tool`` wrap their inline body in
   it, outside :func:`hold_alive`, only when ``user_tool_build.inline_on``
   names the bound tenant. Inside the step, the timer of rule 2 stops for
   that call (as :func:`member_wait` does), and the step takes the "showing"
   place of rule 4 with no ``progress`` event. So a parallel slow call gets
   its line only after "off". "Off" goes on each exit path. With no run
   queue it does nothing.

The event and the line hold no tool argument and no result text.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from acb_common import get_logger
from agent_framework import ContextProvider, FunctionMiddleware

from acb_skills.egress import is_delegation_tool
from acb_skills.tool_guard import tool_name

_log = get_logger("acb_skills.progress_notice")

SOURCE_ID = "metorite-progress-notice"

#: The name of the CUSTOM event on the run's stream.
EVENT = "progress"

#: The line of a read-only call that still runs after :data:`NOTICE_AFTER_S`
#: (the owner's words, 2026-11-13).
LONG_READ_TEXT = (
    "This is a large read. It can take a few minutes to get all the data. "
    "Please wait."
)

#: The line of any other call that still runs after :data:`NOTICE_AFTER_S`.
SLOW_STEP_TEXT = "This is taking longer than usual. Please wait."

#: How long a call runs before the timer sends its line.
NOTICE_AFTER_S = 6.0

#: The longest line. One line, read at a glance.
TEXT_MAX = 300

#: How long the WhatsApp answer waits for an early message that is still on
#: its way. Longer than the send's own bound (``bot_run._TYPING_TIMEOUT_S``).
SETTLE_S = 6.0

#: The tools that wait for the member. Their card is the sign of the wait.
WAITS_FOR_MEMBER: frozenset[str] = frozenset({
    "ask_questions", "ask_user", "request_confirmation", "emit_generative_ui",
})

#: The mark on the run's queue: the keys of the calls whose line shows now.
_OPEN_ATTR = "_progress_notice_open"

#: The second mark on the run's queue: the calls whose line waits, oldest
#: first, while another call's line shows.
_WAIT_ATTR = "_progress_notice_waiting"

#: The mark on a WhatsApp run: its early messages that are still on their way.
_CHANNEL_TASKS_ATTR = "_progress_notice_tasks"


# ── The flag ─────────────────────────────────────────────────────────────────

def progress_notice_on(org: object = None) -> bool:
    """True when ``CHAT_PROGRESS_NOTICE_ORGS`` names *org*. THE reader.

    *org* defaults to the bound tenant of the run. A comma list of org ids, or
    ``*`` for each one. Empty means off, the default. It reads the settings on
    each call, so a flag reload (``docs/flag_reload.md``) applies a change
    with no restart. It fails closed.
    """
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "chat_progress_notice_orgs", "") or "")
    except Exception:
        return False
    entries = {part.strip().lower() for part in raw.split(",") if part.strip()}
    if not entries:
        return False
    if "*" in entries:
        return True
    if org is None:
        try:
            from acb_common.db import current_tenant

            org = current_tenant()
        except Exception:
            return False
    return str(org or "").strip().lower() in entries


# ── The state of one call ────────────────────────────────────────────────────

@dataclass(eq=False)
class _Call:
    """One tool call, from its start to its end."""

    #: The provider's call id. The client puts the line under this step.
    call_id: str | None
    #: The run's own queue, read at the start of the call, or None.
    queue: Any = None
    #: The open WhatsApp run, read at the start of the call, or None.
    channel: Any = None
    #: True once this call has its line: it went, it waits (rule 4), or the
    #: call waited for the member (rule 5).
    sent: bool = False
    #: True once the call ended. A late timer then sends nothing.
    ended: bool = False
    #: True while this call's line shows on the web chat.
    shown: bool = False
    #: True when :class:`ProgressNotice` made this state, and so closes it.
    managed: bool = False
    #: The line that waits while another call's line shows, or None.
    due_text: str | None = None
    #: The timer of the call, or None.
    timer: asyncio.TimerHandle | None = None
    key: str = field(default_factory=lambda: uuid.uuid4().hex)


_CALL: contextvars.ContextVar[_Call | None] = contextvars.ContextVar(
    "progress_notice_call", default=None,
)


def _run_queue() -> Any:
    """The run's own event queue, or None. H-201: never another run's queue."""
    try:
        from orchestrator.executor import resolve_run_queue

        from acb_skills.write_artifact import artifact_context

        return resolve_run_queue((artifact_context() or {}).get("session_id"))
    except Exception:
        return None


#: The sign of life of a long user-tool call (rule 7). It is no line.
HOLD_EVENT = "user_tool.held"

#: The time between two beats. Far under the 120 s idle cap of a native run.
BEAT_EVERY_S = 60.0


def _put_beat(queue: Any) -> None:
    """Put one :data:`HOLD_EVENT` on *queue*. Never raises, because a sign
    of life never breaks a run."""
    with contextlib.suppress(Exception):
        queue.put_nowait({"type": "CUSTOM", "name": HOLD_EVENT, "value": {}})


@contextlib.asynccontextmanager
async def hold_alive(max_s: float | None = None) -> AsyncIterator[None]:
    """Put one beat on the run's own queue each :data:`BEAT_EVERY_S` (rule 7).

    ``build_tool`` and ``run_tool`` wrap their long part in it. The beats
    stop when the block ends: a result, a fault or a cancel. With no run
    queue (a batch run, a test) it does nothing.

    The step deadlines of the tool do not cover every await in the block (a
    row lock in the persist step, for example). So *max_s* is a ceiling: the
    beats stop after it, and the idle watchdog of the run works again. A
    caller passes the sum of its own budgets plus a margin. ``None`` means no
    ceiling, and a caller whose block has no hard deadline must not use it.
    """
    queue = _run_queue()
    if queue is None:
        yield
        return

    async def beat() -> None:
        waited = 0.0
        while max_s is None or waited + BEAT_EVERY_S <= max_s:
            await asyncio.sleep(BEAT_EVERY_S)
            waited += BEAT_EVERY_S
            _put_beat(queue)

    task = asyncio.get_running_loop().create_task(beat())
    try:
        yield
    finally:
        task.cancel()


def _channel_run() -> Any:
    """The open WhatsApp run that can send an early message, or None."""
    try:
        from acb_skills.whatsapp_ui import current_run

        run = current_run()
    except Exception:
        return None
    if run is None or getattr(run, "notify", None) is None:
        return None
    return run


def _new_call(call_id: str | None, *, managed: bool) -> _Call:
    return _Call(call_id=call_id, queue=_run_queue(), channel=_channel_run(), managed=managed)


def _clean(text: Any) -> str:
    line = " ".join(str(text or "").split())
    return line[:TEXT_MAX]


def _is_read(function: Any) -> bool:
    """True when the tool is marked read-only (``tool_annotations``)."""
    try:
        from acb_skills.tool_annotations import get_annotations
    except Exception:  # pragma: no cover — ships with the package
        return False
    inner = getattr(function, "func", None)
    hints = (getattr(inner, "__tool_risk__", None) or getattr(function, "__tool_risk__", None)
             or get_annotations(tool_name(function)))
    return bool(isinstance(hints, dict) and hints.get("read_only"))


# ── The writer ───────────────────────────────────────────────────────────────

async def _notify(run: Any, text: str) -> bool:
    """Send *text* through the channel's early message. Best effort."""
    try:
        sent = bool(await run.notify(text))
    except asyncio.CancelledError:
        raise
    except Exception:  # a nicety: never cost the member the answer
        sent = False
    # A line that did not go leaves the channel's own timer free to send.
    run.notified = sent
    _log.info("progress_notice.channel", sent=sent)
    return sent


def _event(call: _Call, text: str) -> dict[str, Any]:
    value: dict[str, Any] = {"text": text}
    if call.call_id:
        value["tool_call_id"] = call.call_id
    return {"type": "CUSTOM", "name": EVENT, "value": value}


def _put(call: _Call, text: str, showing: set[str]) -> None:
    """Put the line of *call* on its run's queue, and mark it as showing."""
    call.queue.put_nowait(_event(call, text))
    if call.managed:
        showing.add(call.key)
        setattr(call.queue, _OPEN_ATTR, showing)
        call.shown = True


def _to_queue(call: _Call, text: str) -> bool:
    """Put the line of *call* on the run's queue now. While another call's
    line shows, a managed call waits instead (rule 4), and this returns False."""
    queue = call.queue
    if queue is None:
        return False
    try:
        showing: set[str] = getattr(queue, _OPEN_ATTR, None) or set()
        if showing:
            # Another call's line shows now. Parallel calls do not stack, so
            # this line waits until that line goes (:func:`_release`).
            if call.managed and not call.ended:
                call.due_text = text
                waiting: list[_Call] = getattr(queue, _WAIT_ATTR, None) or []
                if call not in waiting:
                    waiting.append(call)
                setattr(queue, _WAIT_ATTR, waiting)
            return False
        _put(call, text, showing)
    except Exception as exc:  # a notice never fails the call
        _log.warning("progress_notice.queue_failed", error=type(exc).__name__)
        return False
    return True


def _send_soon(call: _Call, text: str) -> bool:
    """Send the line of *call* now, from a frame that cannot await. The timer
    of :class:`ProgressNotice` calls it."""
    if call.sent or call.ended:
        # The call has its line already, or a tool's own line waits for it
        # (rule 3). The timer never writes over it.
        return False
    call.sent = True
    channel = call.channel
    if channel is not None:
        if getattr(channel, "notified", False):
            return False
        channel.notified = True  # before the send, so a second line waits
        task = asyncio.get_running_loop().create_task(_notify(channel, text))
        pending: set[asyncio.Task[Any]] = getattr(channel, _CHANNEL_TASKS_ATTR, None) or set()
        pending.add(task)
        setattr(channel, _CHANNEL_TASKS_ATTR, pending)
        task.add_done_callback(pending.discard)
        return True
    return _to_queue(call, text)


async def emit_progress(text: str) -> bool:
    """Tell the member, now, what a slow tool does. THE one writer.

    A tool calls it before a long wait, for example "Adding up 31 totals.
    This can take two minutes." The line replaces the timer's line for this
    call, because each call gets at most one line. Returns True when the line
    went now. While another call's line shows, the line waits and goes when
    that line goes, and this returns False. Never raises.
    """
    if not progress_notice_on():
        return False
    line = _clean(text)
    if not line:
        return False
    call = _CALL.get()
    if call is None:
        # No middleware on this run (a Copilot SDK agent, a direct call): a
        # call of its own, which no timer follows.
        call = _new_call(None, managed=False)
    if call.ended:
        return False
    if call.sent:
        if call.due_text and not call.shown:
            # The timer's line waits behind another call's line. It has not
            # shown, so the tool's own words take its place.
            call.due_text = line
        return False
    channel = call.channel
    if channel is not None:
        call.sent = True
        if getattr(channel, "notified", False):
            return False
        channel.notified = True
        return await _notify(channel, line)
    call.sent = True
    return _to_queue(call, line)


def _release(call: _Call) -> None:
    """Take the line of *call* away: one clear event for the client. Then the
    oldest call that waits and still runs gets its line, once (rule 4)."""
    queue = call.queue
    if queue is None:
        return
    waiting: list[_Call] = getattr(queue, _WAIT_ATTR, None) or []
    if call in waiting:
        waiting.remove(call)
    if not call.shown:
        return
    call.shown = False
    queue.put_nowait(_event(call, ""))
    showing: set[str] = getattr(queue, _OPEN_ATTR, None) or set()
    showing.discard(call.key)
    _promote(queue, showing)


def _promote(queue: Any, showing: set[str]) -> None:
    """When no line shows, the oldest call that waits and still runs gets
    its line, once (rule 4)."""
    if showing:
        return
    waiting: list[_Call] = getattr(queue, _WAIT_ATTR, None) or []
    while waiting:
        nxt = waiting.pop(0)
        if nxt.ended or nxt.shown or not nxt.due_text:
            continue
        _put(nxt, nxt.due_text, showing)
        break


def _close(call: _Call) -> None:
    """End *call*. A call that waits gives up its place, and gets no line."""
    call.ended = True
    try:
        _release(call)
    except Exception as exc:  # a notice never fails the call
        _log.warning("progress_notice.close_failed", error=type(exc).__name__)


def member_wait() -> None:
    """The tool call on this frame now waits for the member on a card (rule 5).

    ``ask_tools.request_confirmation`` and ``ask_questions`` call it before the
    card shows. The call's timer stops, its line goes, and it gets no second
    line after the answer. Outside a call, or with the flag off, it does
    nothing. Never raises.
    """
    call = _CALL.get()
    if call is None or call.ended:
        return
    try:
        call.sent = True
        call.due_text = None
        if call.timer is not None:
            call.timer.cancel()
        _release(call)
    except Exception as exc:  # a notice never fails the call
        _log.warning("progress_notice.member_wait_failed", error=type(exc).__name__)


#: The closed event of the quiet step (rule 8). The value is ``{"on": bool}``
#: and nothing else.
QUIET_EVENT = "quiet_step"


#: The count of the quiet steps now open on a run queue (beside the slot set).
_QUIET_COUNT_ATTR = "_acb_quiet_steps"


def _quiet_event(on: bool) -> dict[str, Any]:
    return {"type": "CUSTOM", "name": QUIET_EVENT, "value": {"on": bool(on)}}


def _quiet_start(queue: Any, key: str) -> None:
    """Take the "showing" place for *key*, and stop the timer of the call on
    this frame (rule 8). The order matters: the place first, so the release
    of a line of this call promotes no parallel call."""
    showing: set[str] = getattr(queue, _OPEN_ATTR, None) or set()
    showing.add(key)
    setattr(queue, _OPEN_ATTR, showing)
    call = _CALL.get()
    if call is not None and not call.ended:
        call.sent = True
        call.due_text = None
        if call.timer is not None:
            call.timer.cancel()
        _release(call)


def _quiet_end(queue: Any, key: str) -> None:
    """Give the "showing" place back. The oldest call that waits gets its
    line now, after "off" (rule 4)."""
    showing: set[str] = getattr(queue, _OPEN_ATTR, None) or set()
    showing.discard(key)
    _promote(queue, showing)


@contextlib.asynccontextmanager
async def quiet_step() -> AsyncIterator[None]:
    """One quiet step on the run's own queue (rule 8). THE one writer of
    :data:`QUIET_EVENT`.

    It puts ``{"on": true}`` when the block starts and ``{"on": false}`` on
    each exit path: a result, a fault, a refusal or a cancel. Inside the
    block, the call on this frame sends no ``progress`` line, and no parallel
    call shows one. With no run queue (a batch run, a test) it does nothing.
    The caller gates it on ``user_tool_build.inline_on``. A notice never
    fails the call, so a fault of the queue is logged and the block runs.
    """
    queue = _run_queue()
    if queue is None:
        yield
        return
    key = f"quiet:{uuid.uuid4().hex}"
    counted = False
    try:
        _quiet_start(queue, key)
        # The event marks the RUN, not the call: "on" goes out on the first
        # overlapping step and "off" on the last, so a client that keeps one
        # boolean stays right when two inline calls overlap (review P2).
        before = int(getattr(queue, _QUIET_COUNT_ATTR, 0) or 0)
        setattr(queue, _QUIET_COUNT_ATTR, before + 1)
        counted = True
        if before == 0:
            queue.put_nowait(_quiet_event(True))
    except Exception as exc:  # a notice never fails the call
        _log.warning("progress_notice.quiet_failed", error=type(exc).__name__)
    try:
        yield
    finally:
        def _off() -> None:
            if not counted:
                return
            left = max(0, int(getattr(queue, _QUIET_COUNT_ATTR, 1) or 1) - 1)
            setattr(queue, _QUIET_COUNT_ATTR, left)
            if left == 0:
                queue.put_nowait(_quiet_event(False))

        # "off" goes out before the slot is freed, so a promoted line follows it.
        for step in (_off, lambda: _quiet_end(queue, key)):
            try:
                step()
            except Exception as exc:  # a notice never fails the call
                _log.warning("progress_notice.quiet_failed", error=type(exc).__name__)


async def settle_channel(run: Any, timeout: float = SETTLE_S) -> None:
    """Let an early message that is on its way land before the answer goes.

    ``bot_run`` awaits it after the run and before the first send, so "Please
    wait" never follows the answer. A send that has not landed in *timeout*
    is cancelled. With no early message on its way it returns at once.
    """
    pending = [t for t in (getattr(run, _CHANNEL_TASKS_ATTR, None) or ()) if not t.done()]
    if not pending:
        return
    _done, late = await asyncio.wait(pending, timeout=timeout)
    for task in late:
        task.cancel()
    if late:
        _log.info("progress_notice.channel_cancelled", count=len(late))


# ── The middleware ───────────────────────────────────────────────────────────

def _exempt(function: Any) -> bool:
    name = tool_name(function)
    if name in WAITS_FOR_MEMBER:
        return True
    inner = getattr(function, "func", None)
    return is_delegation_tool(function) or (inner is not None and is_delegation_tool(inner))


class ProgressNotice(FunctionMiddleware):
    """The timer of each tool call of ONE run (rule 2 of the module)."""

    def __init__(self, after_s: float = NOTICE_AFTER_S) -> None:
        self.after_s = after_s

    async def process(self, context: Any, call_next: Any) -> None:
        function = getattr(context, "function", None)
        try:
            skip = function is None or _exempt(function)
        except Exception:
            skip = True
        if skip:
            await call_next()
            return
        meta = getattr(context, "metadata", None)
        call_id = meta.get("call_id") if isinstance(meta, dict) else None
        call = _new_call(str(call_id) if call_id else None, managed=True)
        if call.queue is None and call.channel is None:
            # Nowhere to show a line: a batch run with no channel, a test.
            await call_next()
            return
        try:
            text = LONG_READ_TEXT if _is_read(function) else SLOW_STEP_TEXT
        except Exception:
            text = SLOW_STEP_TEXT
        token = _CALL.set(call)
        call.timer = asyncio.get_running_loop().call_later(
            self.after_s, _send_soon, call, text,
        )
        try:
            await call_next()
        finally:
            call.timer.cancel()
            _close(call)
            _CALL.reset(token)


class ProgressNoticeProvider(ContextProvider):
    """Adds :class:`ProgressNotice` to ONE run of a native MAF agent.

    ``orchestrator._tool_injection._apply_progress_notice`` attaches it right
    before the number check, so its timer wraps each tool call. It adds no
    tool and no instruction.
    """

    def __init__(self, after_s: float = NOTICE_AFTER_S) -> None:
        super().__init__(SOURCE_ID)
        self.after_s = after_s

    async def before_run(
        self, *, agent: Any, session: Any, context: Any, state: dict[str, Any],
    ) -> None:
        context.extend_middleware(SOURCE_ID, [ProgressNotice(self.after_s)])


__all__ = [
    "BEAT_EVERY_S",
    "EVENT",
    "HOLD_EVENT",
    "LONG_READ_TEXT",
    "NOTICE_AFTER_S",
    "QUIET_EVENT",
    "SETTLE_S",
    "SLOW_STEP_TEXT",
    "SOURCE_ID",
    "TEXT_MAX",
    "WAITS_FOR_MEMBER",
    "ProgressNotice",
    "ProgressNoticeProvider",
    "emit_progress",
    "hold_alive",
    "member_wait",
    "progress_notice_on",
    "quiet_step",
    "settle_channel",
]
