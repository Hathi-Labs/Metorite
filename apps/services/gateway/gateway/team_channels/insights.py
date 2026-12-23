"""What happened in a team chat: the insights (TC-5a, task 6077).

Spec: ``project-docs/specs/team_chats.md`` §6.2 and D-TCH-9. Migration 709
(``team_channel_insights``).

This module is the ONE writer of ``team_channel_insights``, and
:func:`read` is the ONE read of a member. The job
(``gateway/team_chat_insights_job.py``) finds the insights, and
``insight_batch`` is its own read.

Rules that must stay true:

* **A read takes a ``ReadableChannel``.** Only ``chat_read.readable_channels``
  makes one, so a person who is taken off the list loses each insight at the
  next read. No list and no count of insights goes anywhere else.
* **An insight holds no word of a message.** The person, the time and the
  words come from the message, at the read. A message that is gone took its
  insight with it, and :func:`add` gives a message that goes during the call
  no row.
* ``seq`` never leaves the package (``chat_messages``).
* Each function runs in the caller's tenant session, and each statement names
  the bound org (R5). This module commits nothing and logs nothing.

Fence: ``tests/unit/test_team_chats_insights_r8.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import text

from gateway.team_channels import chat_messages
from gateway.team_channels.chat_messages import ChatMessage
from gateway.team_channels.chat_read import NEWEST_FIRST, ReadableChannel
from gateway.team_channels.store import _BOUND_ORG, _execute

#: The four kinds (§6.2). The CHECK of migration 709 holds the same ones.
KINDS: tuple[str, ...] = ("promise", "question", "problem", "decision")
#: The longest label. The CHECK of migration 709 holds the same number.
MAX_LABEL = 120
#: The messages ``m`` that the job and a read look at. A message of a wrong
#: clock lies in the future, and it would stay at the top for ever.
RECENT = ("m.sent_at > now() - interval '30 days' "
          "AND m.sent_at <= now() + interval '1 day'")
#: The most insights of one read, and the longest text of a message in one.
ROWS = 100
EXCERPT = 500


@dataclass(frozen=True)
class NewInsight:
    """One insight that the job found, for :func:`add`."""

    message_id: str
    kind: str
    label: str = field(repr=False)
    due_on: date | None
    sure: bool


@dataclass(frozen=True)
class Insight:
    """One insight, as a reader sees it. The ``repr`` hides the words."""

    id: str
    kind: str
    label: str = field(repr=False)
    due_on: date | None
    sure: bool
    state: str
    message: ChatMessage


#: FOR KEY SHARE waits for a delete of the message that runs, and then finds no
#: message. Without it, the foreign key check fails and the batch is lost. A
#: message that a live delete marked ``deleted`` gets no insight (TC-WA-3).
_ADD_SQL = f"""
INSERT INTO team_channel_insights
       (organization_id, channel_id, message_id, kind, label, due_on, sure)
SELECT m.organization_id, m.channel_id, m.id, n.kind, n.label, n.due_on, n.sure
  FROM unnest(CAST(:ids AS uuid[]), CAST(:kinds AS text[]), CAST(:labels AS text[]),
              CAST(:dues AS date[]), CAST(:sure AS boolean[]))
       AS n (message_id, kind, label, due_on, sure)
  JOIN team_channel_messages m
    ON m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
   AND m.id = n.message_id
   AND m.kind <> 'deleted'
   FOR KEY SHARE OF m
ON CONFLICT (organization_id, channel_id, message_id, kind) DO NOTHING
"""

_CLOSE_SQL = f"""
UPDATE team_channel_insights
   SET state = 'closed'
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND id = ANY (CAST(:ids AS uuid[]))
   AND state = 'open'
"""

_READ_SQL = f"""
SELECT i.id AS insight_id, i.kind AS insight_kind, i.label, i.due_on, i.sure, i.state,
       m.id, m.seq, m.channel_id, m.sent_at, m.kind, m.sender_label, m.sender_address,
       left(m.body, {EXCERPT}) AS body, m.media_name, m.edited,
       m.voice_state
  FROM team_channel_insights i
  JOIN team_channel_messages m
    ON m.organization_id = i.organization_id
   AND m.channel_id = i.channel_id
   AND m.id = i.message_id
 WHERE i.organization_id = {_BOUND_ORG}
   AND i.channel_id = CAST(:cid AS uuid)
   AND {RECENT}
 ORDER BY {NEWEST_FIRST}, i.kind
 LIMIT {ROWS}
"""


#: The insights of the messages of a window, in each group that the member
#: reads (TC-9b, §7.13.2). An item belongs to the day of its message.
_DAY_SQL = f"""
SELECT *
  FROM (SELECT i.id AS insight_id, i.kind AS insight_kind, i.label, i.due_on, i.sure,
               i.state, m.id, m.seq, m.channel_id, m.sent_at, m.kind, m.sender_label,
               m.sender_address, left(m.body, {EXCERPT}) AS body, m.media_name, m.edited, m.voice_state,
               row_number() OVER (PARTITION BY i.channel_id
                                  ORDER BY m.sent_at DESC NULLS LAST, m.seq DESC, i.kind) AS place
          FROM team_channel_insights i
          JOIN team_channel_messages m
            ON m.organization_id = i.organization_id
           AND m.channel_id = i.channel_id
           AND m.id = i.message_id
         WHERE i.organization_id = {_BOUND_ORG}
           AND i.channel_id = ANY (CAST(:ids AS uuid[]))
           AND m.sent_at >= :start
           AND m.sent_at < :end
           AND m.kind <> 'deleted'
           AND {RECENT}) r
 WHERE r.place <= {ROWS}
 ORDER BY r.channel_id, r.sent_at, r.seq, r.insight_kind
"""


async def add(db: Any, channel_id: str, found: Sequence[NewInsight]) -> int:
    """Store what the job found in one batch, and give the count. A message
    that is gone, and an insight that is there already, add no row."""
    if not found:
        return 0
    return int((await _execute(db, _ADD_SQL, {
        "cid": channel_id, "ids": [f.message_id for f in found],
        "kinds": [f.kind for f in found], "labels": [f.label for f in found],
        "dues": [f.due_on for f in found], "sure": [f.sure for f in found],
    })).rowcount or 0)


async def close(db: Any, channel_id: str, ids: Sequence[str]) -> int:
    """Close the open insights *ids* of the group, and give the count."""
    if not ids:
        return 0
    return int((await _execute(
        db, _CLOSE_SQL, {"cid": channel_id, "ids": list(ids)})).rowcount or 0)


def _insight(row: Any) -> Insight:
    m = row._mapping
    return Insight(id=str(m["insight_id"]), kind=m["insight_kind"], label=m["label"],
                   due_on=m["due_on"], sure=bool(m["sure"]), state=m["state"],
                   message=chat_messages._message(row))


async def read_day(db: Any, channels: Sequence[ReadableChannel], start: datetime,
                   end: datetime) -> dict[str, tuple[Insight, ...]]:
    """The insights whose message came from *start* up to *end*, in each group
    of *channels*, oldest message first. At most :data:`ROWS` of each group,
    the newest ones."""
    if not channels:
        return {}
    rows = (await db.execute(text(_DAY_SQL), {
        "ids": [c.id for c in channels], "start": start, "end": end})).all()
    out: dict[str, list[Insight]] = {}
    for row in rows:
        found = _insight(row)
        out.setdefault(found.message.channel_id, []).append(found)
    return {k: tuple(v) for k, v in out.items()}


async def read(db: Any, channel: ReadableChannel) -> tuple[Insight, ...]:
    """The insights of the group, open and closed, newest message first."""
    rows = (await db.execute(text(_READ_SQL), {"cid": channel.id})).all()
    return tuple(
        Insight(id=str(m["insight_id"]), kind=m["insight_kind"], label=m["label"],
                due_on=m["due_on"], sure=bool(m["sure"]), state=m["state"],
                message=chat_messages._message(row))
        for row, m in ((row, row._mapping) for row in rows))
