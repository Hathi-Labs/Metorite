"""Which memory reads failed while a session's memory block was built (task 6865).

A failed read answers "empty", so the agent works without memory. That is right
for one turn. But the block of a session is cached for 600 seconds, and the
cache cannot see the difference between "found nothing" and "could not read".
So each read that fails says so here, and ``get_session_memory`` asks.

A ContextVar carries the list, because the block is built with
``asyncio.gather``, and a new task copies the context. Each copy holds the same
list. Outside of :func:`collect_read_faults`, a note goes nowhere.

⚠️ **Only a fault is a note.** A flag that is off, a refusal of the tenant guard
a missing package and a bad address are the state of the process, and not a fault
of one read. A graph client that could not be built is such a state too, after
the first read noted it: nothing builds it again before a restart.

Fence: ``tests/unit/test_session_memory_cache.py``.
"""
from __future__ import annotations

import contextlib
from collections.abc import Iterator
from contextvars import ContextVar

_FAULTS: ContextVar[list[str] | None] = ContextVar("acb_memory_read_faults", default=None)


@contextlib.contextmanager
def collect_read_faults() -> Iterator[list[str]]:
    """The faults of each memory read in this block, in the order they came."""
    faults: list[str] = []
    token = _FAULTS.set(faults)
    try:
        yield faults
    finally:
        _FAULTS.reset(token)


def note_read_fault(read: str, exc: BaseException) -> None:
    """*read* did not answer. Only the class of *exc* is kept, never its text."""
    faults = _FAULTS.get()
    if faults is not None:
        faults.append(f"{read}: {type(exc).__name__}")
