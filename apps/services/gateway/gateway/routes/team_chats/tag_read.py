"""What Mira reads back of a linked WhatsApp group in a tag run (FO-71b part 4).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b, and
FO-74 for the limits. :class:`TagReader` is a ``GroupHistoryReader`` of
``routes/whatsapp_channel/readback.py`` over ``team_channel_messages``.

Rules that must stay true:

* It reads the ONE channel of the scope, in the org of the scope.
* It reads the live messages (source ``trial``), and never an import, a system
  line or a deleted message.
* **It reads nothing from before the newest person of the group joined the
  list**, because Mira posts the answer to that person too. That holds for the
  message that the tag replies to as well.

Fence: ``tests/unit/test_wac_group_tag_run_r8.py``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from gateway.db import tenant_session
from gateway.routes.whatsapp_channel.readback import (
    Cursor,
    GroupMessage,
    GroupScope,
    ReadbackPolicy,
)
from sqlalchemy import text

_FROM = """
  FROM team_channel_messages m
 WHERE m.organization_id = CAST(:org AS uuid)
   AND m.channel_id = CAST(:chat AS uuid)
   AND m.source = 'trial'
   AND m.kind IN ('text', 'media', 'voice')
   AND m.sent_at >= :not_before
   AND m.sent_at > (SELECT max(p.joined_at) FROM team_channel_participants p
                     WHERE p.organization_id = CAST(:org AS uuid)
                       AND p.channel_id = CAST(:chat AS uuid)
                       AND p.left_at IS NULL)
"""
_SELECT = f"""
SELECT m.id::text AS message_id, m.organization_id::text AS organization_id,
       m.channel_id::text AS chat_id, m.from_bot, m.kind,
       COALESCE(m.sender_label, '') AS sender_name, m.body, m.sent_at
{_FROM}"""
_BEFORE = "   AND (m.sent_at, m.id) < (:at, CAST(:mid AS uuid))\n"
_SINCE = """
   AND m.sent_at > COALESCE((
        SELECT max(o.sent_at) FROM team_channel_messages o
         WHERE o.organization_id = m.organization_id
           AND o.channel_id = m.channel_id
           AND o.from_bot
           AND (CAST(:at AS timestamptz) IS NULL OR o.sent_at < :at)), '-infinity'::timestamptz)
"""
_NEWEST = " ORDER BY m.sent_at DESC NULLS FIRST, m.id DESC LIMIT :n"

_KEEP_SQL = """
SELECT keep_days FROM team_channels
 WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:chat AS uuid)
"""


class TagReader:
    """The reads of one linked group. It holds no text and no state."""

    async def _rows(self, scope: GroupScope, tail: str, not_before: datetime,
                    before: Cursor | None = None, **more: Any) -> list[GroupMessage]:
        sql = _SELECT + (_BEFORE if before else "") + tail
        params = {"org": scope.organization_id, "chat": scope.chat_id,
                  "not_before": not_before, **more}
        if before is not None:
            params.update(at=before.at, mid=before.message_id)
        elif ":at" in sql:
            params["at"] = None
        async with tenant_session(scope.organization_id) as db:
            rows = (await db.execute(text(sql), params)).mappings().all()
        return [GroupMessage(
            message_id=r["message_id"], organization_id=r["organization_id"],
            chat_id=r["chat_id"], account_id="", direction="out" if r["from_bot"] else "in",
            kind=r["kind"], sender_name=r["sender_name"], text=r["body"], at=r["sent_at"],
        ) for r in reversed(rows)]

    async def message(self, scope: GroupScope, wa_message_id: str, *,
                      not_before: datetime) -> GroupMessage | None:
        got = await self._rows(scope, "   AND m.source_key = :key LIMIT 1", not_before,
                               key=str(wa_message_id))
        return got[0] if got else None

    async def since_last_answer(self, scope: GroupScope, *, before: Cursor | None, limit: int,
                                not_before: datetime) -> list[GroupMessage]:
        return await self._rows(scope, _SINCE + _NEWEST, not_before, before, n=int(limit))

    async def page_before(self, scope: GroupScope, *, before: Cursor | None, limit: int,
                          not_before: datetime) -> list[GroupMessage]:
        return await self._rows(scope, _NEWEST, not_before, before, n=int(limit))


class KeepDays:
    """The period of the group (``team_channels.keep_days``) as the policy."""

    async def policy(self, scope: GroupScope) -> ReadbackPolicy:
        async with tenant_session(scope.organization_id) as db:
            days = (await db.execute(text(_KEEP_SQL), {
                "org": scope.organization_id, "chat": scope.chat_id})).scalar()
        return ReadbackPolicy(retention_days=days)
