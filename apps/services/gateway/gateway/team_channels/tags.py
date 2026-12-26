"""The tags of Mira in a linked WhatsApp group (FO-71b part 1, task 6168).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b.
Migration 834 (``team_channel_tags``). :func:`record` is the ONE writer.

A tag is data, and never a guess from the text. It is one of two things:

* ``mention``: the link service says that WhatsApp named the linked device
  (``mentions_me`` of the wire).
* ``reply``: the message answers a stored message of the same group that Mira
  wrote (``from_bot``), or an answer of ``team_channel_answers`` that may be in
  the group (part 3). A person can type on the company phone. Such a message
  is not from Mira, so a reply to it is no tag.

Rules that must stay true:

* **Only the sender of the stored row makes a tag.** The client of a sender
  chooses the id of a message. So a second person can send a message with the
  id of an older one, and the older row stays (``ingest._INSERT_SQL``).
* **Only a message that this transaction added makes a tag.** So a repeat of
  an old message, after a flip of the flag, asks for no answer.
* **A fault here never loses the message.** The door has stored it already, and
  the savepoint keeps it. The tag is lost, and the person can ask again.
* No log line holds a text, a name, a phone or an id of a person.

Fence: ``tests/unit/test_wac_group_tag.py`` (R8).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from acb_common import get_logger
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from gateway.team_channels.ingest import SourceMessage, _digits, _opt
from gateway.team_channels.store import _BOUND_ORG, _channel_uuid, _failure, clean_text

_log = get_logger("gateway.team_channels.tags")

#: How a tag came, as the CHECK of migration 834 names it.
HOW: tuple[str, ...] = ("mention", "reply")
_MAX = 255

#: ``created_at = now()`` holds only for a row of this transaction, because
#: ``now()`` is the start of the transaction, also inside the savepoint.
_RECORD_SQL = f"""
WITH added AS (
    INSERT INTO team_channel_tags (organization_id, channel_id, message_id, how)
    SELECT m.organization_id, m.channel_id, m.id,
           CASE WHEN bool_or(t.mentions) THEN 'mention' ELSE 'reply' END
      FROM unnest(CAST(:keys AS text[]), CAST(:sids AS text[]),
                  CAST(:phones AS text[]), CAST(:mentions AS boolean[]))
           AS t (source_key, sender_id, phone, mentions)
      JOIN team_channel_messages m
        ON m.organization_id = {_BOUND_ORG}
       AND m.channel_id = CAST(:cid AS uuid)
       AND m.source = CAST(:source AS text)
       AND m.source_key = t.source_key
     WHERE m.created_at = now()
       AND NOT m.from_bot
       AND m.kind IN ('text', 'media', 'voice')
       AND (m.sender_id = t.sender_id OR m.sender_address = t.phone)
       AND (t.mentions OR EXISTS (
            SELECT 1 FROM team_channel_messages q
             WHERE q.organization_id = m.organization_id
               AND q.channel_id = m.channel_id
               AND q.source = m.source
               AND q.source_key = m.reply_to_key
               AND q.from_bot)
            -- An answer that is not stored yet, or whose end nobody knows.
            OR EXISTS (
            SELECT 1 FROM team_channel_answers a
             WHERE a.organization_id = m.organization_id
               AND a.channel_id = m.channel_id
               AND a.answer_key = m.reply_to_key
               AND a.state <> 'refused'))
     GROUP BY m.organization_id, m.channel_id, m.id
    ON CONFLICT (organization_id, channel_id, message_id) DO NOTHING
    RETURNING 1
)
SELECT count(*) FROM added
"""


@dataclass(frozen=True)
class Heard:
    """One new message of the live source, and what WhatsApp said of it."""

    message: SourceMessage = field(repr=False)
    mentions_me: bool = False


async def record(db: Any, channel_id: Any, source: str, heard: Iterable[Heard]) -> int:
    """Store a tag for each message of *heard* that tags Mira, in the caller's
    tenant session and transaction, after ``ingest.ingest_messages`` stored the
    messages. Returns the count of the new tags. It never raises for a fault of
    the database: the savepoint rolls back, and the messages stay.
    """
    cid = _channel_uuid(channel_id)
    asked = [h for h in heard if h.mentions_me or h.message.reply_to_key]
    if cid is None or not asked:
        return 0
    values = {
        "cid": cid, "source": source,
        "keys": [clean_text(h.message.source_key, _MAX) for h in asked],
        "sids": [_opt(h.message.sender_id, _MAX) for h in asked],
        "phones": [_digits(h.message.sender_address) for h in asked],
        "mentions": [h.mentions_me for h in asked],
    }
    try:
        async with db.begin_nested():
            added = int((await db.execute(text(_RECORD_SQL), values)).scalar_one())
    except SQLAlchemyError as exc:
        failed = _failure(exc)
    else:
        return added
    _log.warning("team_chats.tag_failed", channel_id=cid, error=failed)
    return 0


# ── The run of a tag (part 4) ───────────────────────────────────────────────

#: A tag older than this gets no answer. The clock is the send time of the message.
FRESH_S = 600
#: A run that did not end by now is dead, so the group can take its next tag.
RUN_DEAD_S = 360

#: One claim at a time for the org, so two workers never give one group two runs.
_CLAIM_TURN_SQL = f"SELECT pg_advisory_xact_lock(hashtextextended('team_tag:' || {_BOUND_ORG}::text, 0))"

_CLAIM_SQL = f"""
UPDATE team_channel_tags t
   SET claimed_at = clock_timestamp()
  FROM team_channel_messages m
 WHERE t.id = (
        SELECT w.id
          FROM team_channel_tags w
          JOIN team_channel_messages x
            ON x.organization_id = w.organization_id
           AND x.channel_id = w.channel_id
           AND x.id = w.message_id
         WHERE w.organization_id = {_BOUND_ORG}
           AND w.claimed_at IS NULL
           AND w.created_at > now() - make_interval(secs => {FRESH_S})
           AND x.sent_at > now() - make_interval(secs => {FRESH_S})
           AND x.kind IN ('text', 'media', 'voice')
           AND btrim(x.body) <> ''
           AND NOT EXISTS (
                SELECT 1 FROM team_channel_tags o
                 WHERE o.organization_id = w.organization_id
                   AND o.channel_id = w.channel_id
                   AND o.claimed_at > now() - make_interval(secs => {RUN_DEAD_S})
                   AND o.finished_at IS NULL)
         ORDER BY (SELECT max(o.claimed_at) FROM team_channel_tags o
                    WHERE o.organization_id = w.organization_id
                      AND o.channel_id = w.channel_id) NULLS FIRST, x.sent_at, x.seq
         LIMIT 1)
   AND m.organization_id = t.organization_id
   AND m.channel_id = t.channel_id
   AND m.id = t.message_id
RETURNING t.id::text AS id, t.channel_id::text AS channel_id,
          t.message_id::text AS message_id, m.source_key, m.reply_to_key,
          m.sender_id, m.sender_address, m.body, m.sent_at
"""

_FINISH_SQL = f"""
UPDATE team_channel_tags
   SET finished_at = clock_timestamp()
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
   AND finished_at IS NULL
"""


@dataclass(frozen=True)
class Claimed:
    """One tag that a worker took. ``repr`` shows its ids only."""

    id: str
    channel_id: str
    message_id: str
    source_key: str = field(repr=False)
    reply_to_key: str | None = field(repr=False)
    sender_id: str | None = field(repr=False)
    sender_address: str | None = field(repr=False)
    body: str = field(repr=False)
    sent_at: datetime = field(repr=False)


async def claim_next(db: Any) -> Claimed | None:
    """Take the oldest tag of the bound org that waits, or None. The caller
    commits before the run. A claimed tag is never given again.

    A tag with no words waits: the transcript of a voice note comes later. The groups
    take turns, so one busy group does not hold the others."""
    await db.execute(text(_CLAIM_TURN_SQL))
    row = (await db.execute(text(_CLAIM_SQL))).mappings().first()
    return None if row is None else Claimed(**row)


async def finish(db: Any, tag_id: str) -> None:
    """End the turn of the group."""
    await db.execute(text(_FINISH_SQL), {"id": tag_id})
