"""The team chats in My Day: three insights at most, and the marks of a member
(TC-6, task 6078).

Spec: ``project-docs/specs/team_chats.md`` §6.3 and §7.8, D-TCH-10. Migration
709 (``team_channel_insight_marks``).

This module is the ONE writer of ``team_channel_insight_marks``. Only
``routes/team_chats/my_day.py`` calls it. ``day_counts.py`` only counts marks.

Rules that must stay true:

* **Each function takes the channels of ``chat_read.readable_channels``**, read
  in the same session. So only a person who is on the list of the group at
  that moment sees an item or marks one.
* No provider of the Shell feed, of WhatsApp reach or of the brief imports
  this module (D-TCH-10). Each of those keeps a copy that leaves the member.
* Each function runs in the caller's tenant session, and each statement names
  the bound org (R5). This module commits nothing, logs nothing and counts
  nothing.

Fences: ``tests/unit/test_team_chats_my_day_r8.py`` and
``tests/unit/test_team_chats_structure.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from gateway.team_channels import chat_messages
from gateway.team_channels.chat_messages import ChatMessage
from gateway.team_channels.chat_read import NEWEST_FIRST, ReadableChannel
from gateway.team_channels.store import _BOUND_ORG, _execute

#: The most items in My Day.
ITEMS = 3
#: The longest text of a message in one item. The page shows two lines.
EXCERPT = 300


@dataclass(frozen=True)
class Item:
    """One item of My Day. The ``repr`` hides the words."""

    id: str
    kind: str
    label: str = field(repr=False)
    due_on: date | None
    message: ChatMessage


#: The member of the session, in the bound org.
_MEMBER = f"""
       u.organization_id = {_BOUND_ORG}
   AND u.status = 'active'
   AND lower(u.email) = :email"""

#: A message of a wrong clock lies in the future, and it would stay on top.
#: The rank: a promise that is due by tomorrow, a problem, a question, another
#: promise. Then the newest message.
_ITEMS_SQL = f"""
SELECT i.id AS insight_id, i.kind AS insight_kind, i.label, i.due_on,
       m.id, m.seq, m.channel_id, m.sent_at, m.kind, m.sender_label, m.sender_address,
       left(m.body, {EXCERPT}) AS body, m.media_name, m.edited,
       m.voice_state
  FROM team_channel_insights i
  JOIN team_channel_messages m
    ON m.organization_id = i.organization_id
   AND m.channel_id = i.channel_id
   AND m.id = i.message_id
 WHERE i.organization_id = {_BOUND_ORG}
   AND i.channel_id = ANY (CAST(:channels AS uuid[]))
   AND i.sure
   AND i.state = 'open'
   AND i.kind IN ('promise', 'question', 'problem')
   AND m.sent_at > now() - interval '7 days'
   AND m.sent_at <= now() + interval '1 day'
   AND (i.kind <> 'question' OR m.sent_at <= now() - interval '24 hours')
   AND NOT EXISTS (
       SELECT 1
         FROM team_channel_insight_marks k
         JOIN app_user u ON u.id = k.user_id
        WHERE k.organization_id = i.organization_id
          AND k.insight_id = i.id
          AND {_MEMBER})
 ORDER BY CASE WHEN i.kind = 'promise' AND i.due_on <= current_date + 1 THEN 0
               WHEN i.kind = 'problem' THEN 1
               WHEN i.kind = 'question' THEN 2
               ELSE 3 END,
          {NEWEST_FIRST}, i.kind
 LIMIT {ITEMS}
"""

#: The insights that the member marked, as "not needed" or as a task. The items
#: above leave the same ones out.
_MARKED_SQL = f"""
SELECT k.insight_id::text
  FROM team_channel_insight_marks k
  JOIN app_user u ON u.id = k.user_id
 WHERE k.organization_id = {_BOUND_ORG}
   AND k.insight_id = ANY (CAST(:ids AS uuid[]))
   AND {_MEMBER}
"""

#: FOR KEY SHARE waits for a delete of the insight that runs, and then finds
#: none. A second mark of the member waits for the first one, and it gives the
#: task that the first one made. "Task" stays when "not needed" comes later.
_MARK_SQL = f"""
INSERT INTO team_channel_insight_marks AS k
       (organization_id, insight_id, user_id, state)
SELECT i.organization_id, i.id, u.id, :state
  FROM team_channel_insights i
  JOIN app_user u
    ON {_MEMBER}
 WHERE i.organization_id = {_BOUND_ORG}
   AND i.id = CAST(:id AS uuid)
   AND i.channel_id = ANY (CAST(:channels AS uuid[]))
   FOR KEY SHARE OF i
ON CONFLICT (organization_id, insight_id, user_id) DO UPDATE
   SET state = CASE WHEN EXCLUDED.state = 'task' THEN 'task' ELSE k.state END
RETURNING k.user_id::text AS user_id, k.task_id::text AS task_id,
       (SELECT s.channel_id::text FROM team_channel_insights s
         WHERE s.organization_id = k.organization_id AND s.id = k.insight_id) AS channel_id,
       (SELECT s.message_id::text FROM team_channel_insights s
         WHERE s.organization_id = k.organization_id AND s.id = k.insight_id) AS message_id
"""

_TASK_SQL = f"""
UPDATE team_channel_insight_marks
   SET task_id = CAST(:task AS uuid)
 WHERE organization_id = {_BOUND_ORG}
   AND insight_id = CAST(:id AS uuid)
   AND user_id = CAST(:uid AS uuid)
"""


@dataclass(frozen=True)
class Mark:
    """The mark of one member on one insight, and the place of its message.
    ``task_id`` is None until :func:`keep_task`."""

    insight_id: str
    user_id: str
    task_id: str | None
    channel_id: str
    message_id: str


async def items(db: Any, channels: Sequence[ReadableChannel], email: str) -> tuple[Item, ...]:
    """The items of the member *email* over the groups *channels*."""
    if not channels:
        return ()
    rows = (await _execute(db, _ITEMS_SQL, {
        "channels": [c.id for c in channels], "email": email.strip().lower()})).all()
    return tuple(
        Item(id=str(m["insight_id"]), kind=m["insight_kind"], label=m["label"],
             due_on=m["due_on"], message=chat_messages._message(row))
        for row, m in ((row, row._mapping) for row in rows))


async def marked(db: Any, ids: Sequence[str], email: str) -> set[str]:
    """The insights of *ids* that the member *email* marked. The caller read
    *ids* from the groups of the member."""
    if not ids:
        return set()
    return {str(r[0]) for r in (await _execute(db, _MARKED_SQL, {
        "ids": list(ids), "email": email.strip().lower()})).all()}


async def mark(
    db: Any, channels: Sequence[ReadableChannel], insight_id: str, email: str, *, state: str,
) -> Mark | None:
    """Mark the insight for the member *email*, in the state ``not_needed`` or
    ``task``. None for an insight that is not in *channels*, and for a bad id.
    It holds the row until the transaction ends."""
    iid = chat_messages._message_uuid(insight_id)
    if iid is None or not channels:
        return None
    row = (await _execute(db, _MARK_SQL, {
        "id": iid, "channels": [c.id for c in channels],
        "email": email.strip().lower(), "state": state})).first()
    return Mark(insight_id=iid, **row._mapping) if row is not None else None


async def keep_task(db: Any, marked: Mark, task_id: str) -> None:
    """Write the task that the member made from the insight."""
    await _execute(db, _TASK_SQL, {
        "id": marked.insight_id, "uid": marked.user_id, "task": task_id})
