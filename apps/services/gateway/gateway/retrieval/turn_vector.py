"""The query vector, kept for one turn (WS-KG KG-3b, ``knowledge_graph.md`` §9).

One question to ``GET /search/company`` may ask two sources for meaning:
Knowledge and Email. Both embed the same words through the one embed door
(``kb_index/embed.py``). Without a cache, the door is called twice.

* The route calls :func:`begin_turn` when ``CONTEXT_RECENCY`` is on. The
  store is a ``ContextVar``, so a request never sees the store of another.
* :func:`remember` keeps a vector and :func:`recall` returns it. The key is
  the org and the folded words. The org comes from the session.
* Only a vector is kept. A failure or a closed flag is not kept, because a
  failure of one source says nothing about the gate of another.
* With no turn begun, :func:`recall` finds nothing. So the route with the
  flag off, and any other caller, behave as before.

**One embed task for the turn** (WS-61 KR-ZERO, task 2974). The door takes
longer than one source may wait, so the route starts the embed at its start
with :func:`start`. The task runs beside the word asks. The meaning ask of
each source awaits the same task with :func:`wait`, and holds no slot and no
session while it waits (task 6027). The wait never cancels the task, so a
later source can still take the vector.

* The route checks each gate before it starts the task. A source checks its
  own gate again before it waits.
* :func:`outcome` says what became of the meaning half: ``ran``,
  ``timed_out``, ``failed`` or ``off``. :func:`embed_ms` gives the time of the
  embed. :func:`note_read` keeps how each vector read ended, and
  :func:`read_ms` gives the time of the slowest one.
* :func:`end_turn` cancels a task that still runs when the answer goes.
* With no task started, :func:`started` is false, and each source makes its
  own call as before.

**The same words again** (task 6027). :func:`start` keeps the vector for
:data:`RECENT_S` in this process, so the next search with the same words
makes no call of the door. The key is the org and the folded words, so no
org reads the vector of another. A caller with no org keeps nothing. Only
:func:`start` reads this store, so the gates of the route come first.
"""

from __future__ import annotations

import asyncio
import time
import weakref
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass

#: The closed list of :func:`outcome` values, as the answer's ``meaning``.
MEANING_RAN = "ran"
MEANING_TIMED_OUT = "timed_out"
MEANING_FAILED = "failed"
MEANING_OFF = "off"
MEANINGS: tuple[str, ...] = (MEANING_RAN, MEANING_TIMED_OUT, MEANING_FAILED, MEANING_OFF)

#: Seconds that a vector stays for the next search with the same words.
RECENT_S = 600.0
#: The most vectors that one process keeps. One holds 1536 floats.
RECENT_MAX = 128

#: The end of its time, and the vector, for each org and folded words.
_Recent = OrderedDict[tuple[str, str], tuple[float, list[float]]]
#: One store for each running event loop, as ``company._SLOTS`` does. A
#: gateway process runs one loop, and a test that starts a loop gets a fresh
#: store.
_RECENT: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Recent] = (
    weakref.WeakKeyDictionary()
)

_TURN: ContextVar[dict[tuple[str, str], list[float]] | None] = ContextVar(
    "company_search_turn_vectors", default=None,
)


@dataclass
class _Embed:
    """The one embed task of a turn, and what became of it."""

    key: tuple[str, str]
    began: float
    task: asyncio.Task[list[float] | None] | None = None
    #: ``ok``, ``failed`` or ``timed_out`` once the task ends. ``None`` while it runs.
    result: str | None = None
    #: The milliseconds the task took, once it ends.
    ms: int | None = None
    #: True once a source took the vector.
    used: bool = False
    #: True once a source stopped its wait before the vector came.
    late: bool = False
    #: True when :func:`start` found the vector of an earlier search.
    cached: bool = False
    #: True once a source asked for the vector.
    waited: bool = False
    #: The ms of the slowest vector read, once one ends.
    read_ms: int | None = None
    #: True once one vector read answered.
    read_ok: bool = False
    #: The worst end of a vector read: ``None``, ``failed`` or ``timed_out``.
    read_fault: str | None = None
    #: The end of each source whose vector read did not answer: ``failed`` or
    #: ``timed_out`` (task 6027). Empty when every read answered.
    read_faults: dict[str, str] | None = None


_EMBED: ContextVar[_Embed | None] = ContextVar("company_search_turn_embed", default=None)


def _key(org: str | None, words: str) -> tuple[str, str]:
    return (str(org or ""), " ".join(str(words or "").split()))


def begin_turn() -> None:
    """Open a fresh store for the current request."""
    _TURN.set({})
    _EMBED.set(None)


def recall(org: str | None, words: str) -> list[float] | None:
    """The vector kept for *words* in this turn, or ``None``."""
    store = _TURN.get()
    return None if store is None else store.get(_key(org, words))


def remember(org: str | None, words: str, vector: list[float] | None) -> None:
    """Keep *vector* for the rest of this turn. No turn, or no vector: no-op."""
    store = _TURN.get()
    if store is not None and vector is not None:
        store[_key(org, words)] = vector


def _recent(key: tuple[str, str]) -> list[float] | None:
    """The vector that an earlier search kept for *key*, or ``None``.

    It first deletes each entry whose time ended, so the words of a member do
    not stay. The store is in the order of those ends.
    """
    store = _RECENT.get(asyncio.get_running_loop())
    if store is None:
        return None
    now = time.monotonic()
    while store and next(iter(store.values()))[0] <= now:
        store.popitem(last=False)
    found = store.get(key) if key[0] else None
    return None if found is None else found[1]


def _keep_recent(key: tuple[str, str], vector: list[float]) -> None:
    """Keep *vector* for :data:`RECENT_S`. A key with no org is not kept:
    callers with no org are not one tenant."""
    if not key[0]:
        return
    store = _RECENT.setdefault(asyncio.get_running_loop(), OrderedDict())
    store.pop(key, None)
    store[key] = (time.monotonic() + RECENT_S, vector)
    while len(store) > RECENT_MAX:
        store.popitem(last=False)


def start(
    org: str | None, words: str, make: Callable[[], Awaitable[list[float] | None]],
    *, budget_s: float,
) -> None:
    """Start the one embed of this turn as a task, with *budget_s* seconds.

    *make* is the call of the door. It runs in a task, so the route goes on
    at once. A timeout or an error is an answer, and the task never raises.
    The caller checks the gates first: this function checks none. When an
    earlier search of the org kept the vector of these words, the task gives
    that vector and never calls *make* (task 6027).
    """
    state = _Embed(key=_key(org, words), began=time.monotonic())
    kept = _recent(state.key)
    state.cached = kept is not None

    async def _run() -> list[float] | None:
        if kept is not None:
            state.result, state.ms = "ok", 0
            return kept
        try:
            vector = await asyncio.wait_for(make(), budget_s)
        except TimeoutError:
            state.result = "timed_out"
            return None
        except Exception:
            state.result = "failed"
            return None
        finally:
            state.ms = round((time.monotonic() - state.began) * 1000)
        state.result = "ok" if vector else "failed"
        if vector:
            _keep_recent(state.key, vector)
        return vector or None

    state.task = asyncio.get_running_loop().create_task(_run())
    _EMBED.set(state)


def started(org: str | None, words: str) -> bool:
    """True when this turn started the embed of *words* for *org*."""
    state = _EMBED.get()
    return state is not None and state.task is not None and state.key == _key(org, words)


async def wait(org: str | None, words: str, budget_s: float | None = None) -> list[float] | None:
    """The vector of the turn's task, or ``None`` after *budget_s* seconds.

    With *budget_s* ``None``, the caller's own deadline bounds the wait. The
    wait shields the task, so a source that gives up never cancels it.
    """
    state = _EMBED.get()
    if state is None or state.task is None or state.key != _key(org, words):
        return None
    state.waited = True
    try:
        if budget_s is None:
            vector = await asyncio.shield(state.task)
        else:
            vector = await asyncio.wait_for(asyncio.shield(state.task), max(0.0, budget_s))
    except TimeoutError:
        state.late = True
        return None
    except asyncio.CancelledError:
        # The caller's own deadline: the source gave up before the vector came.
        if not state.task.done():
            state.late = True
        raise
    if vector is not None:
        state.used = True
    return vector


def note_read(ms: int | None, fault: str | None = None, *, source: str | None = None) -> None:
    """Keep how one vector read of this turn ended (task 6027).

    *ms* is its time from the vector to its end, or ``None`` when no vector
    came to it. *fault* is ``None`` for a read that answered,
    :data:`MEANING_TIMED_OUT` for a late one and :data:`MEANING_FAILED` for
    any other. *source* names the source of a fault for :func:`read_faults`.
    """
    state = _EMBED.get()
    if state is None:
        return
    if ms is not None:
        state.read_ms = max(ms, state.read_ms or 0)
    if fault is None:
        state.read_ok = True
        return
    if state.read_fault != MEANING_TIMED_OUT:
        state.read_fault = fault
    if source:
        if state.read_faults is None:
            state.read_faults = {}
        state.read_faults[source] = fault


def read_ms() -> int | None:
    """The milliseconds of the slowest vector read, or ``None`` with none."""
    state = _EMBED.get()
    return None if state is None else state.read_ms


def read_faults() -> dict[str, str]:
    """The end of each source whose vector read did not answer (task 6027).

    ``{"email": "failed"}`` with an :func:`outcome` of ``ran`` says that the
    read of another source answered and the read of Email did not."""
    state = _EMBED.get()
    return dict(state.read_faults or {}) if state is not None else {}


def read_fault() -> str | None:
    """The worst end of a vector read: ``timed_out``, ``failed`` or ``None``.

    It can stand beside an :func:`outcome` of ``ran``: the read of one source
    answered, and the read of another did not."""
    state = _EMBED.get()
    return None if state is None else state.read_fault


def waited() -> bool:
    """True when a source asked for the vector. When it is false and no read
    noted a fault, no source waits for the embed, so :func:`outcome` never
    says ``timed_out`` (BRAIN-10d)."""
    state = _EMBED.get()
    return state is not None and state.waited


def cached() -> bool:
    """True when the turn took the vector of an earlier search."""
    state = _EMBED.get()
    return state is not None and state.cached


def outcome() -> str:
    """What became of the meaning half: one of :data:`MEANINGS`.

    ``off``: no task started. ``ran``: the vector read of one source
    answered, or no source needed the vector. The vector can then still be on
    its way, for example when no source holds one to compare (BRAIN-10d).
    ``timed_out``: a source stopped its wait first, no vector read answered
    and one ran out of time, or a source waits and the task ran out of time or
    still runs. ``failed``: the door gave no vector, or no vector read
    answered and one failed.
    """
    state = _EMBED.get()
    if state is None or state.task is None:
        return MEANING_OFF
    if state.read_fault is not None and not state.read_ok:
        return state.read_fault
    if state.used:
        return MEANING_RAN
    if state.late:
        return MEANING_TIMED_OUT
    if state.result == "failed":
        return MEANING_FAILED
    if state.result == "ok":
        return MEANING_RAN
    return MEANING_TIMED_OUT if state.waited else MEANING_RAN


def embed_ms() -> int | None:
    """The milliseconds of the turn's embed, or until now while it runs."""
    state = _EMBED.get()
    if state is None:
        return None
    if state.ms is not None:
        return state.ms
    return round((time.monotonic() - state.began) * 1000)


def end_turn() -> None:
    """Cancel the turn's embed task when it still runs. It never raises."""
    state = _EMBED.get()
    if state is not None and state.task is not None and not state.task.done():
        state.task.cancel()
