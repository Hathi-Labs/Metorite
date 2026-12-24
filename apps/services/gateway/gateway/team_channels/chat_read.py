"""Who may read a team chat (TC-2a, task 6036).

Spec: ``project-docs/specs/team_chats.md`` §4. Migration 693
(``team_channel_readers``).

:func:`readable_channels` is the ONE read rule of a team chat. Each read of a
message asks it first, and no caller keeps a copy of the answer.

Rules that must stay true:

* A member reads a channel only when all three are true: the member is
  active in the bound org, the channel is ``active``, and a
  ``team_channel_readers`` row names the member for the channel.
* **Nothing widens it** (D-TCH-3). No role, no ``data:org:read``, no admin
  right and no group. So this module never calls ``resolve_session_access``
  or ``resolve_visibility_for``, and it reads no policy of a channel.
* It reads the rows at each call. A person whom the admin takes off the list
  loses the read at once.
* It takes the org from the bound session, never from an argument (R5). An
  unbound session reads NULL, so it gives nothing.
* A foreign key to ``app_user`` does not name the org. So the statement joins
  the member in the bound org.

Fence: ``tests/unit/test_team_chats_r8.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from gateway.team_channels.store import _BOUND_ORG, _execute

#: The order of each read of ``team_channel_messages``. Two messages of one
#: minute can hold one ``sent_at``, because an Android export has no seconds.
#: The index ``idx_team_channel_messages_newest`` gives this order. ``sent_at`` is
#: NOT NULL here. NULLS FIRST is what DESC means, so the index still fits, and it
#: says the choice to ``test_order_nulls_last.py``. NULLS LAST would cost a sort.
NEWEST_FIRST = "sent_at DESC NULLS FIRST, seq DESC"


@dataclass(frozen=True)
class ReadableChannel:
    """One channel that the member reads. ``reader_since`` is the time that an
    admin named the member. ``keep_days`` is None for "no end"."""

    id: str
    title: str
    kind: str
    keep_days: int | None
    reader_since: datetime


_READABLE_SQL = f"""
SELECT c.id::text AS id, c.title, c.kind, c.keep_days, r.added_at
  FROM app_user u
  JOIN team_channel_readers r
    ON r.organization_id = u.organization_id
   AND r.user_id = u.id
  JOIN team_channels c
    ON c.organization_id = r.organization_id
   AND c.id = r.channel_id
 WHERE u.organization_id = {_BOUND_ORG}
   AND u.status = 'active'
   AND lower(u.email) = :email
   AND c.state = 'active'
 ORDER BY lower(c.title), c.id
"""


#: The same rule for the whole org: who reads one active channel at least.
_READERS_SQL = f"""
SELECT DISTINCT lower(u.email) AS email
  FROM app_user u
  JOIN team_channel_readers r
    ON r.organization_id = u.organization_id
   AND r.user_id = u.id
  JOIN team_channels c
    ON c.organization_id = r.organization_id
   AND c.id = r.channel_id
 WHERE u.organization_id = {_BOUND_ORG}
   AND u.status = 'active'
   AND c.state = 'active'
"""


async def all_readers(db: Any) -> set[str]:
    """Each member of the bound org who reads a channel. A job uses it to pass
    over the others. It gives no channel, and it opens none: the read of a
    member still asks :func:`readable_channels`."""
    return {str(r[0]) for r in (await _execute(db, _READERS_SQL, {})).all()}


async def readable_channels(db: Any, email: str) -> tuple[ReadableChannel, ...]:
    """The channels that the member *email* reads in the bound org, by title.

    *email* is the member of the session, never a value of the request (R5).
    """
    who = (email or "").strip().lower()
    if not who:
        return ()
    rows = (await _execute(db, _READABLE_SQL, {"email": who})).all()
    return tuple(
        ReadableChannel(
            id=m["id"], title=m["title"], kind=m["kind"], keep_days=m["keep_days"],
            reader_since=m["added_at"],
        )
        for m in (row._mapping for row in rows)
    )
