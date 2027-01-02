"""A message that went out answers "sent", also when the database drops after it (task 6754).

Some send routes hold one database session while the mail server or Meta takes the
message. When the database drops that connection, the next statement or the commit
fails. A new mail, a forward and the send of a draft hold none (EM-T4a-4), but the sessions that
they open after the send can still fail. The gateway then answered 503 "The database is busy. Try again in a moment."
The message was gone, so a person or the assistant sent it to a customer twice.

A send route carries :func:`keeps_the_send`, and calls :func:`took` with its answer
at the moment that the provider took the message. From there a lost connection does
not undo the answer. The rows of that request are lost. A route can give the one write
that must not be lost, and it then runs once more on a new connection. When that fails
too, the answer holds ``recorded: False`` and the log says so.

⚠️ Each DATABASE fault after the send counts, not only the texts of ``db_busy``. A lost
connection can come up as a ``PendingRollbackError`` with no cause, because
``member_actions.record_act`` swallows the first error. Each other fault after the send
keeps its 500, and the clients read that as "check Sent first". A database that is busy
BEFORE the send keeps its 503, because nothing went out.
"""
from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any

from acb_common import db_busy, get_logger
from sqlalchemy.exc import SQLAlchemyError

_log = get_logger("gateway.sent_anyway")

#: The limit of the second write. The dead session can still hold the row lock, and a
#: person waits for the answer of a message that is gone already.
WRITE_AGAIN_SECS = 5.0

Write = Callable[[], Awaitable[None]]

#: The answer of the send that runs now. Empty until the provider took it.
_answers: ContextVar[list[tuple[dict[str, Any], Write | None]] | None] = ContextVar(
    "sent_anyway", default=None)


def took(answer: dict[str, Any], write_again: Write | None = None) -> None:
    """The provider took the message. *answer* is what the route says from here.

    *write_again* opens its own session. It must give the same rows when the
    first write did commit, because the connection can drop at the commit."""
    box = _answers.get()
    if box is not None:
        box.append((answer, write_again))


def keeps_the_send[F: Callable[..., Awaitable[Any]]](route: F) -> F:
    """Keep the answer of a send route when the database drops after the send."""

    @functools.wraps(route)
    async def run(*args: Any, **kwargs: Any) -> Any:
        box: list[tuple[dict[str, Any], Write | None]] = []
        token = _answers.set(box)
        try:
            return await route(*args, **kwargs)
        except Exception as exc:
            lost = db_busy.is_db_unavailable(exc)
            if not box or not (lost or isinstance(exc, SQLAlchemyError)):
                raise
            if lost:
                db_busy.mark()
            # The class only: a driver error can hold the values of the row.
            answer, write_again = box[-1]
            _log.error("send.lost_after_send", route=route.__name__, error=type(exc).__name__)
            if write_again is None:
                return answer
            try:
                await asyncio.wait_for(write_again(), WRITE_AGAIN_SECS)
            except Exception as again:
                _log.error("send.not_recorded", route=route.__name__,
                           error=type(again).__name__)
                return {**answer, "recorded": False}
            return answer
        finally:
            _answers.reset(token)

    return run  # type: ignore[return-value]
