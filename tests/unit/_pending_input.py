"""One way to empty the parked HITL cards between two unit tests (task 5866).

``orchestrator.executor._pending_user_input`` is a module-level registry. A test
that parks a card with a fake ``wait`` (nothing resolves it, as
``resolve_user_input`` does in production) leaves the entry behind for the next
test in the same worker. ``test_ask_user_hitl`` and ``test_progress_notice``
then take the stale id with ``next(iter(...))`` and ``resolve_user_input``
answers False. The fixture in ``conftest.py`` calls :func:`drop_all` before and
after each test, so no file needs its own cleanup.
"""
from __future__ import annotations

import contextlib
import sys


def drop_all() -> int:
    """Remove each parked card and cancel its future. Return how many went.

    It looks the executor up in ``sys.modules`` and does not import it: a test
    that never loaded the executor has nothing parked, and the import is slow.
    A future of a closed loop cannot be cancelled, and a fake that a test parked
    may have no ``cancel``. Each is out of the registry either way.
    """
    executor = sys.modules.get("orchestrator.executor")
    registry = getattr(executor, "_pending_user_input", None)
    if not registry:
        return 0
    dropped = 0
    for request_id in list(registry):
        fut = registry.pop(request_id, None)
        dropped += 1
        cancel = getattr(fut, "cancel", None)  # a test may park a fake with no cancel
        if cancel is not None and not fut.done():
            # RuntimeError: the loop of the future is closed.
            with contextlib.suppress(RuntimeError):
                cancel()
    return dropped
