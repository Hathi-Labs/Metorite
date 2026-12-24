"""If Mira may answer in a linked WhatsApp group (FO-71b part 5, task 6753).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b.

:func:`answers_on` is the ONE reader of ``team_channel_policies.answers_on_at``
for a run and for a send. It is True only while all of these hold:

* an admin turned the answers on, and confirmed the notice (TR7). A policy row
  alone turns nothing on.
* the group has an open link, and that link is not newer than the turn-on. So a
  group that an admin unlinks and links again starts off again.

It does not read the pauses, the people or the flag. ``audience`` holds the
people, ``flags`` the flag, and part 3 (task 6751) the pauses.

:func:`states` gives the page one word for each linked group. This module
writes nothing: ``policy.set_answers_on`` is the one writer.

Fence: ``tests/unit/test_team_chats_reply_settings_r8.py``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from gateway.team_channels.audience import MEMBER_SQL
from gateway.team_channels.store import _BOUND_ORG, _channel_uuid

#: No admin turned the answers on.
OFF = "off"
#: Mira answers a person of the company who tags her.
ON = "on"
#: The answers are on, and Mira stays silent: the people of the group are not
#: known, or one of them has no match and is no guest.
WAITING = "waiting"

_FROM_SQL = f"""
  FROM team_chat_wa_links w
  JOIN team_channels c
    ON c.organization_id = w.organization_id
   AND c.id = w.channel_id
   AND c.state = 'active'
  LEFT JOIN team_channel_policies pol
         ON pol.organization_id = w.organization_id
        AND pol.channel_id = w.channel_id
 WHERE w.organization_id = {_BOUND_ORG}
   AND w.unlinked_at IS NULL
"""

_ON = "COALESCE(pol.answers_on_at >= w.linked_at, FALSE)"

_ONE_SQL = f"SELECT {_ON} AS answers_on {_FROM_SQL} AND w.channel_id = CAST(:cid AS uuid)"

_STATES_SQL = f"""
SELECT c.id::text AS id, {_ON} AS answers_on,
       CASE WHEN {_ON} THEN w.people_whole AND NOT EXISTS (
            SELECT 1 FROM team_channel_participants p
             WHERE p.organization_id = c.organization_id
               AND p.channel_id = c.id
               AND p.left_at IS NULL
               AND p.guest_at IS NULL
               AND {MEMBER_SQL} IS NULL) END AS ready
{_FROM_SQL}
"""


async def linked_answers(db: Any, channel_id: Any) -> bool | None:
    """:func:`answers_on`, or None when the channel is no linked group of the
    bound org."""
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    row = (await db.execute(text(_ONE_SQL), {"cid": cid})).first()
    return bool(row[0]) if row is not None else None


async def answers_on(db: Any, channel_id: Any) -> bool:
    """True when an admin let Mira answer in this linked group. Every other
    case is False, and False means silence."""
    return await linked_answers(db, channel_id) is True


async def states(db: Any) -> dict[str, str]:
    """:data:`OFF`, :data:`ON` or :data:`WAITING` for each linked group."""
    return {r.id: OFF if not r.answers_on else ON if r.ready else WAITING
            for r in (await db.execute(text(_STATES_SQL))).all()}
