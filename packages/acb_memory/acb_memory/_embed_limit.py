"""How long a memory call may wait for one embedding.

A SEARCH runs before the model answers, so a person waits for it. The pre-read
of one chat turn makes three or four of them. A WRITE runs in the background,
and a write that gives up loses the fact. So a search gets a short limit, and a
write keeps the long one.

⚠️ **The scope decides, and not the argument of the library.** Mem0 passes
``memory_action="search"`` also while it WRITES: ``add`` embeds the messages to
find the old facts first. Graphiti's embedder gets no argument at all, and
``add_episode`` searches too. So only ``MemoryClient.search`` and
``GraphitiClient.search`` open :func:`search_scope`. A ContextVar carries it,
because ``asyncio.to_thread`` and a new task copy the context.

Fence: ``tests/unit/test_memory_calls_send_proof.py``.
"""
from __future__ import annotations

import contextlib
from collections.abc import Iterator
from contextvars import ContextVar

#: Seconds that one embedding of a search may take. The capability index gives
#: a question the same time (``gateway/routes/tasks/capability.py``).
SEARCH_EMBED_TIMEOUT_S = 2.0

_SEARCHING: ContextVar[bool] = ContextVar("acb_memory_searching", default=False)


@contextlib.contextmanager
def search_scope() -> Iterator[None]:
    """Each embedding in this block is for a person who waits."""
    token = _SEARCHING.set(True)
    try:
        yield
    finally:
        _SEARCHING.reset(token)


def embed_timeout() -> float:
    """The seconds of the next embedding: short in a search, long in a write."""
    from acb_llm.routed import EMBED_TIMEOUT_S

    return SEARCH_EMBED_TIMEOUT_S if _SEARCHING.get() else EMBED_TIMEOUT_S
