"""Stop the whole turn when the budget refuses one model send (task 6368).

Live eval, task 6364. The eval cap refused a model send with HTTP 402. The
batch path then asked a second model for a recovery line, outside the Router
and outside the run's tier policy. Then it started a self-repair. The sibling
sub-runs of the turn ran on for about 145 s after the refusal.

## The rule

A budget refusal is terminal for the TURN. :func:`acb_llm.run_errors.budget_code`
names it. It is HTTP 402 (``credits``), a 403 ``run_ceiling_exceeded``
(``answer_cap``) or a 403 ``build_cap_exceeded`` (``credit_cap``).

* The run that meets it calls :func:`note`. The turn then holds the code.
* Every model client that ``acb_llm.attribution.attributed_openai`` builds
  sends through :class:`BudgetStopTransport`. After the note, each send of
  the turn gets the same refusal locally, and no byte leaves the process. So
  the parent and each sibling stop at their next send.
* ``acb_skills.agent_tools._fan_out`` cancels the sibling branches that still
  run, so they stop at once and not at their next send.

## The turn

:func:`open_turn` opens a turn at the top run, and a nested run joins the turn
of its parent. A child task copies the context, so it holds the SAME
:class:`_Turn` object, and a note in one child reaches the others. A note with
no open turn does nothing.

:func:`turn_slot` gives a per-turn object to another guard of the same turn
(task 6367: the step and spend limits of one answer). The object lives and
dies with the turn, so no count crosses two turns.

Fence (R7): ``tests/unit/test_budget_refusal_stops_run.py``.
"""
from __future__ import annotations

import contextlib
import contextvars
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

__all__ = [
    "SIBLING_STOPPED",
    "BudgetStopTransport",
    "TurnToken",
    "close_turn",
    "detached",
    "note",
    "open_turn",
    "stopped",
    "turn_slot",
]

#: The line for a sub-run that the turn stopped before it gave an answer.
SIBLING_STOPPED = "Not finished: the AI credit limit stopped this answer."

#: The local answer of a send after the stop, for each code. The status and
#: the reason are the ones that ``run_errors.budget_code`` reads, so the
#: refused run gets the same code as the first refusal.
_REFUSAL: dict[str, tuple[int, str | None]] = {
    "credits": (402, None),
    "answer_cap": (403, "run_ceiling_exceeded"),
    "credit_cap": (403, "build_cap_exceeded"),
}


@dataclass
class _Turn:
    """One turn: the top run and every run that it starts."""

    live: bool = True
    code: str | None = None
    #: The per-turn objects of :func:`turn_slot`, by key.
    slots: dict[str, Any] = field(default_factory=dict)


_TURN: contextvars.ContextVar[_Turn | None] = contextvars.ContextVar(
    "acb_llm_budget_turn", default=None,
)


@dataclass(frozen=True)
class TurnToken:
    """What :func:`open_turn` gives back. :func:`close_turn` takes it."""

    turn: _Turn
    opened: bool
    token: contextvars.Token[_Turn | None] | None


def open_turn() -> TurnToken:
    """Join the live turn of this context, or open a new one.

    A turn that its top run closed is not live, so a later run on the same
    task opens a new turn and does not read the old stop."""
    cur = _TURN.get()
    if cur is not None and cur.live:
        return TurnToken(turn=cur, opened=False, token=None)
    turn = _Turn()
    return TurnToken(turn=turn, opened=True, token=_TURN.set(turn))


def close_turn(tok: TurnToken | None) -> None:
    """Close a turn that :func:`open_turn` opened. A joined turn stays open.

    It never raises. The reset can fail when an async generator ends on
    another context, and the ``live`` flag then closes the turn."""
    if tok is None or not tok.opened:
        return
    tok.turn.live = False
    if tok.token is not None:
        with contextlib.suppress(Exception):
            _TURN.reset(tok.token)


@contextlib.contextmanager
def detached() -> Iterator[None]:
    """Clear the turn on this context for the length of the block.

    A detached run (``call_agent_background``) is started inside the block.
    Its task copies a context with no turn, so it opens a turn of its own.
    The parent's stop does not stop it, and its stop does not stop the
    parent. The parent's turn comes back when the block ends."""
    token = _TURN.set(None)
    try:
        yield
    finally:
        with contextlib.suppress(Exception):
            _TURN.reset(token)


def note(code: str | None) -> None:
    """Record that the budget refused a send of this turn, with *code*.

    The first code stays. A code that is not a budget code, or no open turn,
    does nothing. It never raises."""
    if code not in _REFUSAL:
        return
    cur = _TURN.get()
    if cur is not None and cur.live and cur.code is None:
        cur.code = code


def stopped() -> str | None:
    """The budget code that stopped this turn, or None."""
    cur = _TURN.get()
    if cur is None or not cur.live:
        return None
    return cur.code


def turn_slot[T](key: str, make: Callable[[], T] | None = None) -> T | None:
    """The object at *key* of the live turn of this context, or None.

    With *make*, the first call of a turn makes the object. With no *make*,
    the call only looks it up and makes nothing. Each later call of the same
    turn, in the top run or in a nested run, gets the SAME object. With no
    live turn it gives None and makes nothing. Task 6367.
    """
    cur = _TURN.get()
    if cur is None or not cur.live:
        return None
    slot = cur.slots.get(key)
    if slot is None and make is not None:
        slot = cur.slots[key] = make()
    return slot


def _refusal(request: httpx.Request, code: str) -> httpx.Response:
    """The local refusal of a send after the stop. No byte leaves."""
    status, reason = _REFUSAL[code]
    error: dict[str, str] = {
        "message": "the budget stopped this turn",
        "type": "budget_stopped",
        "code": code,
    }
    if reason:
        error["reason"] = reason
    return httpx.Response(status, request=request, json={"error": error})


class BudgetStopTransport(httpx.AsyncBaseTransport):
    """Refuse each model send locally after the turn met a budget refusal."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self._inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        code = stopped()
        if code is not None:
            return _refusal(request, code)
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()
