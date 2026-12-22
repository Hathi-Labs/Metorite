"""What the job of the insights reads of a team chat (TC-5a, task 6077).

Spec: ``project-docs/specs/team_chats.md`` §6.2 and D-TCH-11.

This is a read with NO member. So only the job
(``gateway/team_chat_insights_job.py``) may import this module
(``test_team_chats_structure.py``). A member reads through ``insights.read``.

:func:`waiting` names the groups with new messages, and :func:`read_batch`
gives the next batch of one group. A group is read only when it is active,
when it has a reader who is an active member, and when it has a payer. The
payer is the member of the newest import whose member is active (D-TCH-11). So
the group goes on when the person who added the newest file leaves (TC-L6).
Else it is the active member who made the open link of Connect WhatsApp
(D-TCH-11a). With neither, the job does not read the group. The zone of a
batch is the zone of the newest import, else the zone of the org.

**The cursor.** ``seq`` counts over every group, and an import that runs holds
numbers that nobody sees yet. But the imports of ONE group take turns on the
row of the group (``ingest.ingest_messages``), and each one takes its numbers
after it has the row. So no message of a group comes later with a lower number
than one that is committed, and the highest committed number is a safe cursor.

Each function runs in the caller's tenant session, and each statement names
the bound org (R5). This module logs nothing.

Fence: ``tests/unit/test_team_chats_insights_r8.py``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import text

from gateway.team_channels import chat_messages
from gateway.team_channels.chat_messages import ChatMessage
from gateway.team_channels.chat_read import NEWEST_FIRST
from gateway.team_channels.insights import RECENT
from gateway.team_channels.store import _BOUND_ORG

#: The messages of one call, and the ones before them that it also shows.
BATCH = 60
CONTEXT = 20
#: The most open insights that one call shows.
OPEN = 30


@dataclass(frozen=True)
class OpenInsight:
    """An insight that a later message can close."""

    id: str
    kind: str
    label: str = field(repr=False)
    message: ChatMessage


@dataclass(frozen=True)
class Batch:
    """One batch of a group. ``was`` is the cursor that the job read, and
    ``to`` is where it goes when the batch is done. ``more`` says that more
    messages wait behind it."""

    member: str = field(repr=False)
    tz: str
    was: int | None
    to: int
    more: bool
    messages: tuple[ChatMessage, ...]
    context: tuple[ChatMessage, ...]
    open: tuple[OpenInsight, ...]
    #: The database time of the read, under the row lock of the group. A
    #: remove of a person after it makes the batch stale (§5.1).
    read_at: datetime
    #: The id and the row version (``xmin``) of each message that the call
    #: shows, read under the same lock. A live edit or delete after the read
    #: makes a new version, and the batch is then stale (TC-WA-3).
    stamps: tuple[tuple[str, str], ...] = field(default=(), repr=False)


#: The kinds that the model sees. The cursor passes the others too.
_SEEN = "m.kind IN ('text', 'media', 'voice')"

#: An active group ``c`` with a reader and a payer (D-TCH-11, D-TCH-11a).
#: The payer is the member of the newest import whose member is active (``iu``).
#: Else it is the active member who made the open link (``lu``). With neither,
#: the WHERE drops the group. The zone is the one of the newest import of all
#: (``last``), whoever added it. Each join names the org of ``c``.
_GROUP = f"""team_channels c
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

_WAITING_SQL = f"""
SELECT c.id::text
  FROM {_GROUP}
   AND EXISTS (
       SELECT 1
         FROM team_channel_messages m
        WHERE m.organization_id = {_BOUND_ORG}
          AND m.channel_id = c.id
          AND {RECENT}
          AND m.seq > COALESCE(c.insight_seq, 0))
 ORDER BY c.id
"""

#: SKIP LOCKED: an import that runs holds the row for minutes, and the write
#: after the call would wait for it. Its end puts a new job on the queue.
_GROUP_SQL = f"""
SELECT lower(COALESCE(iu.email, lu.email)) AS member, last.tz, c.insight_seq
  FROM {_GROUP}
   AND c.id = CAST(:cid AS uuid)
   FOR NO KEY UPDATE OF c SKIP LOCKED
"""

_TOP_SQL = f"""
SELECT max(m.seq)
  FROM team_channel_messages m
 WHERE m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
"""

_NEW_SQL = f"""
SELECT {chat_messages._COLUMNS}
  FROM team_channel_messages m
 WHERE m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
   AND {RECENT}
   AND m.seq > CAST(:was AS bigint)
   AND m.seq <= CAST(:top AS bigint)
   AND {_SEEN}
 ORDER BY m.seq
 LIMIT {BATCH + 1}
"""

_CONTEXT_SQL = f"""
SELECT {chat_messages._COLUMNS}
  FROM team_channel_messages m
 WHERE m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
   AND {RECENT}
   AND m.sent_at <= :at
   AND (m.sent_at < :at OR m.seq < CAST(:seq AS bigint))
   AND {_SEEN}
 ORDER BY {NEWEST_FIRST}
 LIMIT {CONTEXT}
"""

#: The row version of each message of a batch. An UPDATE always writes a new
#: ``xmin``, and a lock of the row does not.
_STAMPS_SQL = f"""
SELECT m.id::text, m.xmin::text
  FROM team_channel_messages m
 WHERE m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
   AND m.id = ANY(CAST(:ids AS uuid[]))
"""

#: An import can bring old messages late. They never close a newer item.
_OPEN_SQL = f"""
SELECT i.id AS insight_id, i.kind AS insight_kind, i.label, {chat_messages._COLUMNS}
  FROM team_channel_insights i
  JOIN team_channel_messages m
    ON m.organization_id = i.organization_id
   AND m.channel_id = i.channel_id
   AND m.id = i.message_id
 WHERE i.organization_id = {_BOUND_ORG}
   AND i.channel_id = CAST(:cid AS uuid)
   AND i.state = 'open'
   AND i.kind <> 'decision'
   AND m.sent_at <= :newest
   AND {RECENT}
 ORDER BY {NEWEST_FIRST}
 LIMIT {OPEN}
"""


async def waiting(db: Any) -> list[str]:
    """The groups of the org that hold a message which the job did not read."""
    return list((await db.execute(text(_WAITING_SQL))).scalars())


async def read_batch(db: Any, channel_id: str) -> Batch | None:
    """The next batch of the group. None when the job must not read it, or
    when an import of it runs. ``messages`` can be empty."""
    group = (await db.execute(text(_GROUP_SQL), {"cid": channel_id})).first()
    if group is None:
        return None
    member, tz, was = group
    if not tz:
        # A live group has no import. Its zone is the zone of the org.
        from gateway.brief.planner import org_zone

        tz = (await org_zone(db)).key
    read_at = (await db.execute(text("SELECT clock_timestamp()"))).scalar_one()
    # The top is safe as a cursor. Every insert of a message holds the row lock
    # of its group (``ingest._OPEN_SQL``), and _GROUP_SQL holds it here. So no
    # import is open that could commit a lower ``seq`` after this read.
    top = max((await db.execute(text(_TOP_SQL), {"cid": channel_id})).scalar_one() or 0, was or 0)
    rows = (await db.execute(
        text(_NEW_SQL), {"cid": channel_id, "was": was or 0, "top": top})).all()
    more, rows = len(rows) > BATCH, rows[:BATCH]
    to = int(rows[-1]._mapping["seq"]) if more else top
    # A file can hold older messages than the one before it.
    rows.sort(key=lambda r: (r._mapping["sent_at"], r._mapping["seq"]))
    context: list[Any] = []
    held: list[Any] = []
    if rows:
        first = rows[0]._mapping
        context = list((await db.execute(text(_CONTEXT_SQL), {
            "cid": channel_id, "at": first["sent_at"], "seq": first["seq"]})).all())
        held = list((await db.execute(text(_OPEN_SQL), {
            "cid": channel_id, "newest": rows[-1]._mapping["sent_at"]})).all())
    shown = [str(r._mapping["id"]) for r in (*rows, *context)]
    stamps: tuple[tuple[str, str], ...] = ()
    if shown:
        stamps = tuple((str(r[0]), str(r[1])) for r in (await db.execute(
            text(_STAMPS_SQL), {"cid": channel_id, "ids": shown})).all())
    return Batch(
        member=member, tz=tz, was=was, to=to, more=more,
        messages=tuple(chat_messages._message(r) for r in rows),
        context=tuple(chat_messages._message(r) for r in reversed(context)),
        open=tuple(OpenInsight(str(r._mapping["insight_id"]), r._mapping["insight_kind"],
                               r._mapping["label"], chat_messages._message(r)) for r in held),
        read_at=read_at, stamps=stamps)
