"""The line of an answer that used its credits (RUN-CEIL-1, task 4718).

Production, December 2026: a customer lost four long reports. Each one read
for minutes, then the Console refused the next model call (403
``run_ceiling_exceeded``), and the run ended with no text. The saved reply was
empty.

The run now ends with one line that the SERVER writes, with no model call:
what the run did so far and how to go on. ``executor._answer_cap_end`` sends
it just before the ``RUN_ERROR``, so the live chat, the saved row and the
stored session hold the same words.

The line holds tool NAMES as labels only: the label of a connected system
(``event_translator.mcp_server_of``), or the label of a tool pack. It never
holds an argument, a result or a number of credits.

Fence (R7): ``tests/unit/test_answer_cap.py``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["RunSteps", "budget_line", "stop_line"]

#: The code of ``acb_llm.run_errors`` that this module answers.
CODE = "answer_cap"

#: The most systems that the line names.
_MAX_SYSTEMS = 3


def _system_of(event: Mapping[str, Any]) -> str:
    """The label of the system that a ``TOOL_CALL_START`` event uses, or ""."""
    stamp = event.get("mcp")
    if isinstance(stamp, Mapping) and stamp.get("label"):
        return str(stamp["label"]).strip()
    from acb_skills.skill_families import SKILL_FAMILIES
    from acb_skills.tool_packs import PACKS, pack_of_tool

    slug = pack_of_tool(str(event.get("toolCallName") or ""), PACKS)
    return str(SKILL_FAMILIES[slug].get("label") or "") if slug else ""


class RunSteps:
    """The finished tool calls of one run, as the member sees them.

    The executor gives it each tool event that goes to the chat, so a hidden
    call never counts. No method raises.
    """

    def __init__(self) -> None:
        self.done = 0
        self.systems: list[str] = []
        self._open: dict[str, dict[str, Any]] = {}

    def started(self, event: Mapping[str, Any]) -> None:
        """Note a ``TOOL_CALL_START``."""
        self._open[str(event.get("toolCallId") or "")] = dict(event)

    def ended(self, event: Mapping[str, Any]) -> None:
        """Count a ``TOOL_CALL_RESULT``, unless the call failed."""
        start = self._open.pop(str(event.get("toolCallId") or ""), None)
        if event.get("success") is False:
            return
        self.done += 1
        try:
            system = _system_of(start or {})
        except Exception:  # a name is extra: the count stands
            return
        if system and system not in self.systems:
            self.systems.append(system)


def _names(systems: list[str]) -> str:
    """*systems* as words: ``A``, ``A and B``, ``A, B and 2 more``."""
    shown = list(systems[:_MAX_SYSTEMS])
    if len(systems) > _MAX_SYSTEMS:
        shown.append(f"{len(systems) - _MAX_SYSTEMS} more")
    if len(shown) < 2:
        return "".join(shown)
    return f"{', '.join(shown[:-1])} and {shown[-1]}"


#: How to go on, when the next run reads what this one read.
_NEXT_KEPT = "Ask me to continue, or ask for a smaller part."

#: How to go on, when the next run reads nothing of it. A new try then uses the
#: credits of a whole answer again, so the line never invites one.
_NEXT_LOST = (
    "This chat does not keep what I read, so a new try starts again. "
    "Ask for a smaller part."
)


def stop_line(steps: RunSteps, *, kept: bool) -> str:
    """What the stopped answer says to the member. Plain words, no model.

    *kept* is True only when the native session of the run was saved. A shared
    chat keeps none, and so does a run whose session is too large."""
    parts = ["I stopped here because this answer reached its limit."]
    if steps.done:
        count = "1 step" if steps.done == 1 else f"{steps.done} steps"
        where = f", in {_names(steps.systems)}" if steps.systems else ""
        parts.append(f"So far I finished {count}{where}.")
    parts.append(_NEXT_KEPT if kept else _NEXT_LOST)
    return " ".join(parts)


def budget_line(code: str | None) -> str:
    """The one line of a batch run that a budget refusal stopped (task 6368).

    The server writes it, with no model call. ``credits`` (a 402) is the
    sentence of ``acb_llm.routed.OUT_OF_CREDITS``. ``answer_cap`` and
    ``credit_cap`` are the :func:`stop_line` of a run that kept nothing,
    because a batch run saves no session."""
    if code == "credits":
        from acb_llm.routed import OUT_OF_CREDITS

        return str(OUT_OF_CREDITS)
    return stop_line(RunSteps(), kept=False)
