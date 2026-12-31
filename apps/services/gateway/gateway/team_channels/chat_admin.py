"""What the routes and the sweep of Team chats ask about the groups (TC-2b,
task 6043).

Spec: ``project-docs/specs/team_chats.md`` §4 and §7.2. The routes are in
``routes/team_chats``. ``store`` writes the groups, and ``chat_read`` says who
reads one. This module holds the rest: the list that an admin sees, the one
title of a group, the turn of an import, the time zone of the last one, the
delete of the messages that are older than the period of their group, and the
remove of the messages of one person (TC-L3, §5.1).

Rules that must stay true:

* It gives no text, no sender and no phone of a message. The list holds a
  count and two times (§4).
* :func:`forget_sender` takes a ``ReadableChannel``, so only a reader of the
  group removes a person from it. It is the ONE writer of
  ``team_channel_forgotten_senders``, and it gives a count only.
* Each function runs in the caller's tenant session, and each statement names
  the bound org (R5). It commits nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text

from gateway.team_channels.chat_read import ReadableChannel
from gateway.team_channels.ingest import _digits, label_key, sender_hashes
from gateway.team_channels.store import (
    _BOUND_ORG,
    IMPORT_PREFIX,
    TeamChannelError,
    _channel_uuid,
    _title,
)


@dataclass(frozen=True)
class OrgChannel:
    """One active group of the org, as an admin sees it."""

    id: str
    title: str
    kind: str
    keep_days: int | None


@dataclass(frozen=True)
class Reader:
    """A named person of one group. ``active`` is False for a member whose
    status is not ``active``, who reads nothing."""

    email: str
    name: str
    active: bool


@dataclass(frozen=True)
class Extent:
    """How many messages the store holds of one group, and from when to when."""

    message_count: int = 0
    first_at: datetime | None = None
    last_at: datetime | None = None


#: The turn of the org: ``pg_try_advisory_xact_lock`` never waits, and the end
#: of the transaction gives it back. The transaction form is the one that a
#: pooler in transaction mode allows.
_TURN_SQL = (
    "SELECT pg_try_advisory_xact_lock(hashtextextended("
    "'team_chats:' || current_setting('app.tenant_id', true), 0))"
)

_TITLE_SQL = f"""
SELECT 1
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND state = 'active'
   AND lower(btrim(title)) = lower(:title)
   AND id IS DISTINCT FROM CAST(:cid AS uuid)
 LIMIT 1
"""

_CHANNELS_SQL = f"""
SELECT id::text AS id, title, kind, keep_days
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND state = 'active'
 ORDER BY lower(title), id
"""

_READERS_SQL = f"""
SELECT r.channel_id::text AS channel_id, u.email,
       COALESCE(NULLIF(btrim(u.display_name), ''), u.email) AS name,
       u.status = 'active' AS active
  FROM team_channel_readers r
  JOIN app_user u
    ON u.id = r.user_id
   AND u.organization_id = r.organization_id
 WHERE r.organization_id = {_BOUND_ORG}
   AND r.channel_id = ANY (CAST(:ids AS uuid[]))
 ORDER BY lower(u.email)
"""

_EXTENT_SQL = f"""
SELECT g.id::text AS id, s.n, s.first_at, s.last_at
  FROM unnest(CAST(:ids AS uuid[])) AS g (id)
 CROSS JOIN LATERAL (
       SELECT count(*) AS n, min(m.sent_at) AS first_at, max(m.sent_at) AS last_at
         FROM team_channel_messages m
        WHERE m.organization_id = {_BOUND_ORG}
          AND m.channel_id = g.id) s
"""

#: The last import of an active group. ``tz`` is NULL for a group with none.
_LAST_IMPORT_SQL = f"""
SELECT (SELECT i.tz
          FROM team_channel_imports i
         WHERE i.organization_id = c.organization_id
           AND i.channel_id = c.id
         ORDER BY i.created_at DESC, i.id
         LIMIT 1) AS tz
  FROM team_channels c
 WHERE c.organization_id = {_BOUND_ORG}
   AND c.id = CAST(:cid AS uuid)
   AND c.state = 'active'
"""


_PERIODS_SQL = f"""
SELECT id::text AS id, keep_days
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND keep_days IS NOT NULL
 ORDER BY id
"""

#: The oldest rows first, through ``idx_team_channel_messages_newest``. The
#: cutoff is the one of ``ingest``, so no import brings a row back.
_DELETE_SQL = f"""
DELETE FROM team_channel_messages
 WHERE organization_id = {_BOUND_ORG}
   AND id IN (
       SELECT m.id
         FROM team_channel_messages m
        WHERE m.organization_id = {_BOUND_ORG}
          AND m.channel_id = CAST(:cid AS uuid)
          AND m.sent_at < now() - make_interval(hours => 24 * CAST(:days AS integer))
          AND EXISTS (
              SELECT 1 FROM team_channels c
               WHERE c.organization_id = {_BOUND_ORG}
                 AND c.id = CAST(:cid AS uuid)
                 AND c.keep_days = CAST(:days AS integer))
        ORDER BY m.sent_at
        LIMIT CAST(:n AS integer))
"""


async def take_turn(db: Any) -> bool:
    """Take the one turn of the org until this transaction ends. False when
    another transaction holds it. An import and a new title need it: so one
    import runs at a time, and two requests cannot make one title twice."""
    return bool((await db.execute(text(_TURN_SQL))).scalar_one())


async def title_taken(db: Any, title: str, *, but: str | None = None) -> bool:
    """True when an active group of the org, other than *but*, has the title.

    It compares without case and without outer spaces. Call :func:`take_turn`
    first. Raises ``bad_title``.
    """
    row = (await db.execute(text(_TITLE_SQL), {"title": _title(title), "cid": but})).first()
    return row is not None


async def org_channels(db: Any) -> tuple[OrgChannel, ...]:
    """Each active group of the org, for an admin. It opens no message."""
    rows = (await db.execute(text(_CHANNELS_SQL))).all()
    return tuple(OrgChannel(m["id"], m["title"], m["kind"], m["keep_days"])
                 for m in (r._mapping for r in rows))


_FILE_GROUPS_SQL = f"""
SELECT id::text AS id, title
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND kind = 'whatsapp_group'
   AND state = 'active'
   AND provider_id LIKE '{IMPORT_PREFIX}%'
"""


def title_key(title: str) -> str:
    """The key that two titles share when they name one group: no case and
    no outer space, as :func:`title_taken` compares them."""
    return str(title or "").strip().casefold()


async def file_groups(db: Any) -> dict[str, str]:
    """Each active group from a file of the org, by :func:`title_key`. The
    page offers "Join the history from the file" for a live group with the
    same title (TC-WA-3). It opens no message."""
    rows = (await db.execute(text(_FILE_GROUPS_SQL))).all()
    return {title_key(r._mapping["title"]): r._mapping["id"] for r in rows}


async def readers_of(db: Any, ids: Sequence[str]) -> dict[str, list[Reader]]:
    """The named people of each group, by email."""
    out: dict[str, list[Reader]] = {i: [] for i in ids}
    if out:
        for row in (await db.execute(text(_READERS_SQL), {"ids": list(ids)})).all():
            m = row._mapping
            out[m["channel_id"]].append(Reader(m["email"], m["name"], bool(m["active"])))
    return out


async def extents(db: Any, ids: Iterable[str]) -> dict[str, Extent]:
    """The count and the dates of each group."""
    asked = list(ids)
    if not asked:
        return {}
    rows = (await db.execute(text(_EXTENT_SQL), {"ids": asked})).all()
    return {m["id"]: Extent(int(m["n"]), m["first_at"], m["last_at"])
            for m in (r._mapping for r in rows)}


async def last_import_tz(db: Any, channel_id: str) -> str | None:
    """The time zone of the last import of an active group, or None when it
    has no import. It is the default of the next one, and no more: the phone
    of a second person can be in another zone (§5). Raises ``no_channel``."""
    cid = _channel_uuid(channel_id)
    row = None
    if cid is not None:
        row = (await db.execute(text(_LAST_IMPORT_SQL), {"cid": cid})).first()
    if row is None:
        raise TeamChannelError("no_channel", "the org holds no such active channel")
    return row._mapping["tz"]


async def periods(db: Any) -> list[tuple[str, int]]:
    """Each group of the org that keeps its messages for a number of days."""
    rows = (await db.execute(text(_PERIODS_SQL))).all()
    return [(m["id"], int(m["keep_days"])) for m in (r._mapping for r in rows)]


async def delete_older(db: Any, channel_id: str, days: int, *, limit: int) -> int:
    """Delete at most *limit* messages of the group that are older than *days*.
    It deletes none when the period of the group is not *days* any more."""
    result = await db.execute(text(_DELETE_SQL), {"cid": channel_id, "days": days, "n": limit})
    return int(result.rowcount or 0)


# ── The remove of one person (TC-L3, §5.1) ──────────────────────────────────

#: The shortest label that removes the insights that name it. A shorter one,
#: such as "Al", is a part of too many words.
MIN_NAMED = 3

#: The row of the group. FOR NO KEY UPDATE, as ``ingest`` takes it: an import
#: that runs ends first, and the next one reads the new hashes.
_LOCK_SQL = f"""
SELECT 1
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:cid AS uuid)
   AND state = 'active'
   FOR NO KEY UPDATE
"""

#: The labels and the insights of the group. Python picks the ones that name
#: the person with ``ingest.label_key``, so SQL applies no second rule.
_LABELS_SQL = f"""
SELECT DISTINCT sender_label
  FROM team_channel_messages
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND sender_label IS NOT NULL
"""

_INSIGHT_LABELS_SQL = f"""
SELECT id::text AS id, label
  FROM team_channel_insights
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
"""

#: The insights whose words name the person. The model can name a person in
#: an item of another person's message. The insights of the messages that go
#: go with them, by their key.
_FORGET_INSIGHTS_SQL = f"""
DELETE FROM team_channel_insights
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND id = ANY (CAST(:ids AS uuid[]))
"""

_FORGET_MESSAGES_SQL = f"""
DELETE FROM team_channel_messages
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND (sender_label = ANY (CAST(:labels AS text[]))
        OR (CAST(:address AS text) IS NOT NULL
            AND sender_address = CAST(:address AS text)))
"""

#: ``clock_timestamp()`` and not ``now()``: the time is read after the row
#: lock, so it is later than each batch that the job read before the lock. A
#: second remove of one person moves the time, so it stops a batch too.
_FORGOTTEN_SQL = f"""
INSERT INTO team_channel_forgotten_senders
       (organization_id, channel_id, sender_hash, forgotten_at)
SELECT c.organization_id, c.id, h.hash, clock_timestamp()
  FROM team_channels c
 CROSS JOIN unnest(CAST(:hashes AS text[])) AS h (hash)
 WHERE c.organization_id = {_BOUND_ORG}
   AND c.id = CAST(:cid AS uuid)
ON CONFLICT (organization_id, channel_id, sender_hash)
DO UPDATE SET forgotten_at = EXCLUDED.forgotten_at
"""

#: The check of a batch of the insight job (§6.2), in two statements. The
#: first takes the row lock, and so waits for a remove that runs. The second
#: takes a new snapshot after that wait, so it sees the row of that remove.
#: One statement would keep the snapshot from before the wait. The remove
#: makes no new version of the group row, so the recheck of a lock does not
#: help there.
_BATCH_LOCK_SQL = f"""
SELECT 1
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:cid AS uuid)
   AND state = 'active'
   FOR NO KEY UPDATE
"""

_BATCH_GOOD_SQL = f"""
SELECT NOT EXISTS (
       SELECT 1 FROM team_channel_forgotten_senders
        WHERE organization_id = {_BOUND_ORG}
          AND channel_id = CAST(:cid AS uuid)
          AND forgotten_at >= CAST(:read_at AS timestamptz))
"""

#: A message of the batch that still stands, with another row version than
#: the read saw: a live edit or delete ran after the read. A message that went
#: is no change here, because the add finds no row for it.
_BATCH_CHANGED_SQL = f"""
SELECT EXISTS (
       SELECT 1
         FROM unnest(CAST(:ids AS uuid[]), CAST(:stamps AS text[])) AS s (id, stamp)
         JOIN team_channel_messages m
           ON m.organization_id = {_BOUND_ORG}
          AND m.channel_id = CAST(:cid AS uuid)
          AND m.id = s.id
        WHERE m.xmin::text <> s.stamp)
"""


async def forget_sender(
    db: Any, channel: ReadableChannel, label: str, address: str | None,
) -> int:
    """Remove each message of one person from *channel*, and keep the person
    out of each later import. Gives the count of the messages that went.

    A message goes when its label has the ``label_key`` of *label*, or when
    *address* is given and the phone is its phone. An insight goes with its
    message, and so does an insight whose label holds that key. The caller
    checks the label and the address first. It runs in the caller's
    transaction. Raises ``no_channel`` for a group that went away.
    """
    key = label_key(label)
    digits = _digits(address) if address else None
    hashes = list(sender_hashes(label, digits))
    if (await db.execute(text(_LOCK_SQL), {"cid": channel.id})).first() is None:
        raise TeamChannelError("no_channel", "the org holds no such active channel")
    cid = {"cid": channel.id}
    if len(key) >= MIN_NAMED:
        rows = (await db.execute(text(_INSIGHT_LABELS_SQL), cid)).all()
        ids = [r.id for r in rows if key in label_key(r.label)]
        if ids:
            await db.execute(text(_FORGET_INSIGHTS_SQL), {**cid, "ids": ids})
    labels = [r[0] for r in (await db.execute(text(_LABELS_SQL), cid)).all()
              if key and label_key(r[0]) == key]
    gone = await db.execute(text(_FORGET_MESSAGES_SQL),
                            {**cid, "labels": labels, "address": digits})
    if hashes:
        await db.execute(text(_FORGOTTEN_SQL), {"cid": channel.id, "hashes": hashes})
    return int(gone.rowcount or 0)


async def batch_still_good(
    db: Any, channel_id: str, read_at: Any,
    stamps: Sequence[tuple[str, str]] = (),
) -> bool:
    """Lock the row of the group for the write of one batch of the insight
    job. False when the group is gone, or when an admin removed a person
    after *read_at*, the database time of the read of the batch. Also False
    when a message of *stamps* (``Batch.stamps``) has a new row version: a
    live edit or delete ran during the call (TC-WA-3). The job then writes
    nothing, and a later run reads the group again (§5.1)."""
    if (await db.execute(text(_BATCH_LOCK_SQL), {"cid": channel_id})).first() is None:
        return False
    # A second statement: its snapshot comes after the wait for the lock.
    if not (await db.execute(text(_BATCH_GOOD_SQL),
                             {"cid": channel_id, "read_at": read_at})).scalar_one():
        return False
    if not stamps:
        return True
    changed = (await db.execute(text(_BATCH_CHANGED_SQL), {
        "cid": channel_id, "ids": [i for i, _ in stamps],
        "stamps": [s for _, s in stamps]})).scalar_one()
    return not changed


_NAMES_SQL = f"""
SELECT lower(email) AS email, btrim(display_name) AS name
  FROM app_user
 WHERE organization_id = {_BOUND_ORG}
   AND lower(email) = ANY(CAST(:emails AS text[]))
   AND NULLIF(btrim(display_name), '') IS NOT NULL
"""


async def names_of(db: Any, emails: Iterable[str]) -> dict[str, str]:
    """The name of each member of the bound org in *emails* who has one."""
    rows = await db.execute(text(_NAMES_SQL), {"emails": sorted({e.lower() for e in emails})})
    return {r.email: r.name for r in rows.all()}
