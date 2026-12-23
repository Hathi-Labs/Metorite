"""The counts of a day of the team chats, for one member (TC-9d, task 6328).

Spec: ``project-docs/specs/team_chats.md`` §7.13.5 item 6, D-TCH-13.

This is the ONE door of the team chats for the morning push
(``reach/groups_push.py``). D-TCH-10 keeps the insights out of ``reach``, because
a push leaves Metorite. So this module gives integers, and never a text, a
label, a name, a group or an id of a message.

* It calls the reads of ``GET /team-chats/day``: ``chat_messages.read_day`` and
  ``insights.read_day``. The marks of the member come from ``my_day``.
* :func:`chat_read.readable_channels` is the read rule. An admin whom no list
  names reads no group, so the admin gets None.
* It runs in the caller's tenant session, and it logs nothing.
* Each statement has a LOCAL time limit of :data:`TIMEOUT_MS`. The caller is the
  one loop that sends the reminders of every org, so a slow count must not
  hold it.

Fences: ``tests/unit/test_team_chats_day_push_r8.py`` and
``tests/unit/test_team_chats_structure.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from gateway.team_channels import chat_messages, chat_read, insights, my_day
from gateway.team_channels.store import TeamStoreError

#: The kinds that wait for a person, as in My Day (§6.3).
_WAITING = frozenset({"promise", "question", "problem"})

#: The LOCAL ``statement_timeout`` of each statement, in milliseconds. A count is
#: four statements, so the most is 4 s.
TIMEOUT_MS = 1_000
_LIMIT_SQL = "SELECT set_config('statement_timeout', :ms, true)"
#: The SQLSTATE of a statement that the limit cancelled.
_CANCELLED = "57014"


class TooSlow(Exception):
    """One statement ran past :data:`TIMEOUT_MS`. The session still works."""


@dataclass(frozen=True)
class Counts:
    """What one day holds. Each value is a floor for a group that is over the
    cap of its read (``chat_messages.DAY_SCAN``, ``insights.ROWS``)."""

    messages: int
    #: The groups that had a message.
    groups: int
    #: The sure and open promises, questions and problems, less the ones that
    #: the member marked.
    open_points: int


async def read(db: Any, email: str, start: datetime, end: datetime) -> Counts | None:
    """The counts from *start* up to *end* in the groups that *email* reads.
    None when the member reads no group. It raises :class:`TooSlow` past the limit."""
    before = (await db.execute(text("SELECT current_setting('statement_timeout')"))).scalar_one()
    try:
        async with db.begin_nested():  # a cancel ends this part only
            await db.execute(text(_LIMIT_SQL), {"ms": str(TIMEOUT_MS)})
            found = await _read(db, email, start, end)
            await db.execute(text(_LIMIT_SQL), {"ms": before})
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) != _CANCELLED:
            raise
        raise TooSlow from None
    except TeamStoreError as exc:  # a read of `store._execute`
        if not exc.failure.endswith(f":{_CANCELLED}"):
            raise
        raise TooSlow from None
    return found


async def _read(db: Any, email: str, start: datetime, end: datetime) -> Counts | None:
    channels = await chat_read.readable_channels(db, email)
    if not channels:
        return None
    days = await chat_messages.read_day(db, channels, start, end, messages=False)
    counts = [day.count for day in days.values() if day.count]
    if not counts:
        return Counts(0, 0, 0)
    found = await insights.read_day(db, channels, start, end)
    waiting = {i.id for items in found.values() for i in items
               if i.sure and i.state == "open" and i.kind in _WAITING}
    marked = await my_day.marked(db, sorted(waiting), email)
    return Counts(sum(counts), len(counts), len(waiting - marked))


async def readers(db: Any) -> set[str]:
    """The address of each member who reads one group at least, in lower case."""
    return await chat_read.all_readers(db)
