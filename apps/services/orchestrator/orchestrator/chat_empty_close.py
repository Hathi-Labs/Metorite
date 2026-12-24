"""One closing call for a native run that did tool work and wrote no text (task 6369).

Task 6364, a live eval: a small model ended two turns after one or two tool
calls, with 0 output tokens. The member got only the closing line of
``executor._native_no_text_end`` ("Say continue ..."). With this flag on, the
executor first asks the model once more, with tools off, to answer from the
tool results that the run already has. The closing line goes out only when
that call fails, times out or is empty too.

Rules that bind:

1. **Dark.** ``CHAT_EMPTY_CLOSE_ORGS`` (a comma list of organization ids, or
   ``*``) opens it. Empty is the default, and then the executor makes no
   extra call and sends the same events as before. The org is the bound
   tenant of the run, never request input (R5).
2. **One call.** At most one closing call for each turn, bounded by
   :data:`CLOSE_TIMEOUT_S`.
3. **Tools off.** The call sends ``tool_choice="none"`` and keeps the tool
   list, because a model API refuses a history with tool calls and no tools.
   A tool call in the answer stops the stream before the tool runs.
4. **No text in a log.** The caller logs ``executor.native_no_text_closed``
   with the count of characters and the type of a fault only.

Fence: ``tests/unit/test_native_no_text_close.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

#: The bound of the one closing call, in seconds.
CLOSE_TIMEOUT_S = 60.0

#: The last user message of the closing call.
NUDGE = (
    "Write your answer to the member now from the tool results above. "
    "Do not call a tool."
)

#: The options of the closing call: the tools stay, and the model may call none.
CLOSE_OPTIONS: dict[str, Any] = {"tool_choice": "none"}


def chat_empty_close_on(org: object = None) -> bool:
    """True when ``CHAT_EMPTY_CLOSE_ORGS`` names *org*. THE reader.

    *org* defaults to the bound tenant of the run. A comma list of org ids,
    or ``*`` for each one. Empty means off. It reads the settings on each
    call, so a flag reload applies a change. It fails closed.
    """
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "chat_empty_close_orgs", "") or "")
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


def session_messages(turn: Any) -> list[Any]:
    """The messages that the loaded session of *turn* holds now, or ``[]``.

    The session saves the run when its stream ends. So after the stream, the
    list holds the earlier turns, the input of this run and its tool work. A
    turn with no usable session gives ``[]``. Never raises.
    """
    try:
        if turn is None or not getattr(turn, "usable", False):
            return []
        from orchestrator.native_session_store import HISTORY_SOURCE_ID

        bucket = turn.session.state.get(HISTORY_SOURCE_ID)
        messages = bucket.get("messages") if isinstance(bucket, dict) else None
        return list(messages) if isinstance(messages, list) else []
    except Exception:
        return []


def closing_messages(
    run_input: Any, updates: Sequence[Any], stored: Sequence[Any] = (),
) -> list[Any]:
    """The messages of the closing call, then :data:`NUDGE` as a user message.

    With *stored* (the messages of a loaded session, :func:`session_messages`)
    they are the stored messages, so the call keeps the earlier turns. With
    none they are the input of the run, then the messages of its updates (the
    tool calls and their results). The call runs with no session, so it saves
    nothing, and the nudge never enters the stored session.
    """
    from agent_framework import AgentResponse, Message, normalize_messages

    if stored:
        messages = list(stored)
    else:
        messages = list(normalize_messages(run_input))
        messages.extend(AgentResponse.from_updates(list(updates)).messages)
    messages.append(Message("user", [NUDGE]))
    return messages


def _text_events(
    events: list[dict[str, Any]], parts: list[str], held: list[dict[str, Any]],
    shown: bool,
) -> tuple[list[dict[str, Any]], bool, bool]:
    """The text events of one update that may go out now.

    Returns ``(out, shown, stop)``. The text goes into *parts*. The events
    wait in *held* until the text holds a character that is not a space, and
    then *shown* is True. *stop* is True at a tool call.
    """
    out: list[dict[str, Any]] = []
    for ev in events:
        et = str(ev.get("type") or "")
        if et.startswith("TOOL_CALL"):
            return out, shown, True
        if not et.startswith("TEXT_MESSAGE"):
            continue
        if et == "TEXT_MESSAGE_CONTENT":
            parts.append(str(ev.get("delta") or ""))
        if not shown and not "".join(parts).strip():
            held.append(ev)
            continue
        if not shown:
            shown = True
            out.extend(held)
            held.clear()
        out.append(ev)
    return out, shown, False


async def closing_answer_events(
    view: Any, messages: list[Any], run_id: str, result: dict[str, Any],
    *, timeout_s: float = CLOSE_TIMEOUT_S,
) -> AsyncIterator[dict[str, Any]]:
    """Stream the one closing call of *view* as TEXT_MESSAGE events.

    *view* is the object that the run called ``run`` on. The call streams
    with :data:`CLOSE_OPTIONS`. Only text events go out, and the open message
    is closed at the end. *result* gets ``ok`` (text went out), ``chars``,
    ``text`` (for the session, never for a log) and ``reason`` (the type of a
    fault, or ``empty``, ``timeout`` or ``tool_call``). Never raises.
    """
    from orchestrator.event_translator import (
        TranslationState,
        close_text_message,
        translate_update,
    )

    result.update(ok=False, chars=0, text="", reason="")
    state = TranslationState(run_id)
    parts: list[str] = []
    # The events wait here until the text holds a character that is not a
    # space. So an answer of spaces only sends no bubble.
    held: list[dict[str, Any]] = []
    shown = False
    agen: Any = None
    deadline = time.monotonic() + timeout_s
    try:
        agen = view.run(messages, stream=True, options=dict(CLOSE_OPTIONS)).__aiter__()
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            try:
                update = await asyncio.wait_for(agen.__anext__(), timeout=left)
            except StopAsyncIteration:
                break
            out, shown, stop = _text_events(
                translate_update(update, state), parts, held, shown,
            )
            for ev in out:
                yield ev
            if stop:
                result["reason"] = "tool_call"
                break
    except TimeoutError:
        result["reason"] = "timeout"
    except Exception as exc:  # the closing line still goes out
        result["reason"] = type(exc).__name__
    finally:
        if agen is not None:
            with contextlib.suppress(Exception):
                await agen.aclose()
    closing = close_text_message(state)
    for ev in closing:
        if ev.get("type") == "TEXT_MESSAGE_CONTENT":
            parts.append(str(ev.get("delta") or ""))
    if shown or "".join(parts).strip():
        for ev in [*held, *closing]:
            yield ev
    text = "".join(parts)
    result["text"] = text
    result["chars"] = len(text)
    result["ok"] = bool(text.strip())
    if not result["ok"] and not result["reason"]:
        result["reason"] = "empty"


__all__ = [
    "CLOSE_OPTIONS",
    "CLOSE_TIMEOUT_S",
    "NUDGE",
    "chat_empty_close_on",
    "closing_answer_events",
    "closing_messages",
    "session_messages",
]
