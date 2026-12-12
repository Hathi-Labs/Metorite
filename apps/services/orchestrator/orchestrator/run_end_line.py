"""The one line of a reply that ended with no answer text (tasks 6228, 6226).

Production, 2026-12-12: a member stopped a run that had read mail, searched
the web and opened a page. The run had sent no answer text yet, so the fold
saved an empty reply, and the chat showed an empty bubble with no word. A run
whose card waited too long parked, and its reply saved empty too.

So the server ends such a reply with one line of its own:

* A Stop (``stream_relay.cancel_run`` wrote the Stop mark) of a run with no
  answer text: ``Stopped.``, and what the run did so far, counted by the kind
  of its tool steps (:func:`stopped_line`). The drain's ``finally`` of
  ``stream_relay.start_detached`` sends it (:func:`push_stopped_line`).
* A park (``pending_ask.park``) of a run with no answer text:
  :data:`WAITING_LINE`. The park sends it (:func:`push_waiting_line`) only
  where a late Approve can NOT go on in the same reply (RESUME-2b, case A).
  Where it can, a line in the stream would stay in the middle of the resumed
  answer. So there the fold of the save adds it, and only to the saved row
  (``gateway.chat_fold.persist_final_assistant_message``). The resumed fold
  writes the row again from the events, so the line goes.

Each line goes into the thread's stream as ordinary text events, the same
AG-UI events that the model's text uses, before the terminal event and
before the fold. So the live chat, the chat proxy's checkpoint and the
gateway's fold all read the same words, and no fold changes. A reply that
already holds answer text gets no line.

Fence: ``tests/unit/test_chat_stopped_line.py``. The browser's twin of
:func:`stopped_line` is ``stoppedLine`` in
``workbench/control_plane/src/lib/chatStop.ts``. Change both together.
"""
from __future__ import annotations

import asyncio
import contextlib
import uuid
from typing import Any

from acb_common import get_logger

_log = get_logger("orchestrator.run_end_line")

#: The lead of the line of a stopped run.
STOPPED = "Stopped."

#: The line of a parked run with no answer text.
WAITING_LINE = "Waiting for your OK on the card above."

#: The prefix of the message id of a line. Each fold reads it as plain text.
LINE_ID_PREFIX = "run-end-"

#: The most time that one push of a line may take. A slow Redis must not
#: hold the end of the run, and the save after it.
PUSH_TIMEOUT_S = 2.0

# The kinds of tool step, in the words of the line. A closed list.
_MAIL, _WEB, _PAGE, _OTHER = "mail", "web", "page", "other"
_MAIL_WRITES = ("send", "draft", "reply", "forward", "delete", "move", "archive")


def tool_kind(name: str) -> str:
    """The kind of the tool *name*: mail read, web search, page open, or other."""
    n = str(name or "").lower()
    if "web_search" in n or "search_web" in n:
        return _WEB
    if "fetch_page" in n or "fetch_url" in n or "open_page" in n:
        return _PAGE
    if ("mail" in n or "inbox" in n) and not any(w in n for w in _MAIL_WRITES):
        return _MAIL
    return _OTHER


def _phrase(kind: str, count: int, after_named: bool) -> str:
    if kind == _MAIL:
        return "read 1 email" if count == 1 else f"read {count} emails"
    if kind == _WEB:
        return "searched the web" if count == 1 else f"searched the web {count} times"
    if kind == _PAGE:
        return "opened a page" if count == 1 else f"opened {count} pages"
    other = "other " if after_named else ""
    return f"ran 1 {other}step" if count == 1 else f"ran {count} {other}steps"


def stopped_line(tool_events: list[dict[str, Any]] | None) -> str:
    """The line of a stopped run with no answer text.

    *tool_events* are the tool steps of the fold (``tool_events`` of
    ``gateway.chat_fold.fold_run_events``). A step counts once by its id.
    The named kinds come in the order of their first step, and the other
    steps come last. No step gives :data:`STOPPED` alone."""
    counts: dict[str, int] = {}
    seen: set[str] = set()
    for ev in tool_events or []:
        tid = str(ev.get("id") or "")
        if tid and tid in seen:
            continue
        if tid:
            seen.add(tid)
        kind = tool_kind(str(ev.get("name") or ""))
        counts[kind] = counts.get(kind, 0) + 1
    if not counts:
        return STOPPED
    named = [k for k in counts if k != _OTHER]
    parts = [_phrase(k, counts[k], False) for k in named]
    if _OTHER in counts:
        parts.append(_phrase(_OTHER, counts[_OTHER], bool(named)))
    return f"{STOPPED} So far: {', '.join(parts)}."


def line_events(line: str) -> list[dict[str, Any]]:
    """The chat events of *line*: one text message, or none."""
    if not line:
        return []
    mid = f"{LINE_ID_PREFIX}{uuid.uuid4().hex}"
    return [
        {"type": "TEXT_MESSAGE_START", "messageId": mid, "role": "assistant"},
        {"type": "TEXT_MESSAGE_CONTENT", "messageId": mid, "delta": line},
        {"type": "TEXT_MESSAGE_END", "messageId": mid},
    ]


def _fold(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    from gateway.chat_fold import fold_run_events

    return fold_run_events(events)


def has_answer_text(folded: dict[str, Any] | None) -> bool:
    """True when the fold *folded* holds answer text."""
    return bool(str((folded or {}).get("content") or "").strip())


async def _stream_fold(thread_id: str, organization_id: str) -> dict[str, Any] | None:
    from orchestrator.stream_relay import replay_events

    events = await replay_events(
        thread_id, since_id="0-0", count=10_000, drain=True,
        organization_id=organization_id,
    )
    return _fold(events)


async def _push_line(thread_id: str, line: str, organization_id: str) -> None:
    from orchestrator.stream_relay import push_event

    for event in line_events(line):
        await push_event(thread_id, event, organization_id=organization_id)


async def _stopped_line_now(thread_id: str, organization_id: str) -> str:
    from orchestrator.steer import was_stopped

    if not await was_stopped(thread_id, organization_id=organization_id):
        return ""
    folded = await _stream_fold(thread_id, organization_id)
    if has_answer_text(folded):
        return ""
    return stopped_line((folded or {}).get("tool_events"))


async def push_stopped_line(thread_id: str, *, organization_id: str | None) -> bool:
    """Send the line of a stopped run into its stream. True when sent.

    The drain's ``finally`` of ``stream_relay.start_detached`` calls it,
    before the run reads as inactive and before the save. It sends only when
    the Stop mark of the thread is set and the fold of the stream has no
    answer text. Never raises, and never waits longer than
    :data:`PUSH_TIMEOUT_S`."""
    if not thread_id or not organization_id:
        return False

    async def _go() -> bool:
        line = await _stopped_line_now(thread_id, organization_id)
        if not line:
            return False
        await _push_line(thread_id, line, organization_id)
        return True

    try:
        sent = await asyncio.wait_for(asyncio.shield(_go()), timeout=PUSH_TIMEOUT_S)
    except BaseException:
        _log.warning("run_end_line.stopped_failed", thread_id=thread_id[:12])
        return False
    if sent:
        _log.info("run_end_line.stopped", thread_id=thread_id[:12])
    return sent


async def push_waiting_line(thread_id: str, *, organization_id: str | None) -> bool:
    """Send :data:`WAITING_LINE` into the stream of a parked run. True when sent.

    ``pending_ask.park`` calls it before its parked ``RUN_FINISHED``, and
    only where no late Approve can go on in the same reply. It sends only
    when the fold of the stream has no answer text. Never raises."""
    if not thread_id or not organization_id:
        return False
    with contextlib.suppress(BaseException):
        folded = await asyncio.wait_for(
            _stream_fold(thread_id, organization_id), timeout=PUSH_TIMEOUT_S)
        if has_answer_text(folded):
            return False
        await _push_line(thread_id, WAITING_LINE, organization_id)
        _log.info("run_end_line.waiting", thread_id=thread_id[:12])
        return True
    _log.warning("run_end_line.waiting_failed", thread_id=thread_id[:12])
    return False


def last_end_is_park(events: list[dict[str, Any]]) -> bool:
    """True when the last ``RUN_FINISHED`` of *events* is a park."""
    for ev in reversed(events):
        if ev.get("type") == "RUN_FINISHED":
            return ev.get("parked") is True
    return False


def with_waiting_line(
    folded: dict[str, Any] | None, events: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """*folded*, with :data:`WAITING_LINE` as its content when the stream
    ended in a park and the fold holds no answer text. Else *folded* as it
    is. Only the save calls it (``gateway.chat_fold``): the folds stay the
    same in the browser and on the server."""
    if folded is None or has_answer_text(folded) or not last_end_is_park(events):
        return folded
    return {**folded, "content": WAITING_LINE}
