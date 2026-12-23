"""Who pays for the AI work of one team chat (D-TCH-11, D-TCH-11a, D-TCH-14).

Spec: ``project-docs/specs/team_chats.md`` §6.2 and §7.11 item 5. The insights
(``insight_batch.py``) and the voice notes (``routes/team_chats/voice.py``) read the one rule here.

The payer is the member of the newest import whose member is active. Else it is
the active member who made the open link of Connect WhatsApp. A group with
neither has no payer. A group that is not active, or that has no reader who is
an active member, has no payer either: nobody can read what the work gives.

Each statement names the bound org (R5). This module logs nothing.

Fences: ``tests/unit/test_team_chats_insights_r8.py``,
``tests/unit/test_team_chats_voice_r8.py``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from gateway.team_channels.store import _BOUND_ORG

#: The address of the payer in :data:`GROUP`.
PAYER = "lower(COALESCE(iu.email, lu.email))"

#: An active group ``c`` with a reader and a payer (D-TCH-11, D-TCH-11a).
#: The payer is the member of the newest import whose member is active (``iu``).
#: Else it is the active member who made the open link (``lu``). With neither,
#: the WHERE drops the group. The zone is the one of the newest import of all
#: (``last``), whoever added it. Each join names the org of ``c``.
GROUP = f"""team_channels c
  LEFT JOIN LATERAL (
       SELECT i.tz
         FROM team_channel_imports i
        WHERE i.organization_id = c.organization_id
          AND i.channel_id = c.id
        ORDER BY i.created_at DESC, i.id
        LIMIT 1) last ON true
  LEFT JOIN LATERAL (
       SELECT u.email
         FROM team_channel_imports p
         JOIN app_user u
           ON u.organization_id = p.organization_id
          AND lower(u.email) = p.imported_by
          AND u.status = 'active'
        WHERE p.organization_id = c.organization_id
          AND p.channel_id = c.id
        ORDER BY p.created_at DESC, p.id
        LIMIT 1) iu ON true
  LEFT JOIN LATERAL (
       SELECT l.linked_by
         FROM team_chat_wa_links l
        WHERE l.organization_id = c.organization_id
          AND l.channel_id = c.id
          AND l.unlinked_at IS NULL
        ORDER BY l.linked_at DESC NULLS LAST, l.id
        LIMIT 1) link ON true
  LEFT JOIN app_user lu
    ON lu.organization_id = c.organization_id
   AND lu.id = link.linked_by
   AND lu.status = 'active'
 WHERE c.organization_id = {_BOUND_ORG}
   AND c.state = 'active'
   AND COALESCE(iu.email, lu.email) IS NOT NULL
   AND EXISTS (
       SELECT 1
         FROM team_channel_readers r
         JOIN app_user a
           ON a.id = r.user_id
          AND a.organization_id = r.organization_id
        WHERE r.organization_id = c.organization_id
          AND r.channel_id = c.id
          AND a.status = 'active')"""

_PAYER_SQL = f"SELECT {PAYER} FROM {GROUP} AND c.id = CAST(:cid AS uuid)"


async def payer_of(db: Any, channel_id: str) -> str | None:
    """The address of the member who pays for the channel, or None."""
    return (await db.execute(text(_PAYER_SQL), {"cid": channel_id})).scalar_one_or_none()
