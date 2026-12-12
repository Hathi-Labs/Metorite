"""How a message comes into a team chat (TC-2a, task 6036).

Spec: ``project-docs/specs/team_chats.md`` §5. Migration 693
(``team_channel_messages`` and ``team_channel_imports``).

:func:`ingest_messages` is the ONE writer of ``team_channel_messages``. Each
source gives its messages to it as :class:`SourceMessage`. The export file
does so through :func:`from_export`. ``store.archive_channel`` deletes the
rows of a removed group, and the sweep of TC-2b deletes the old ones.

Rules that must stay true:

* It runs in the caller's tenant session, in ONE transaction that the caller
  owns. It commits nothing and it sets no savepoint, so a failure in the
  middle leaves no row. It takes no org from its arguments (R5).
* It locks the row of the channel first. So two sources of one channel take
  turns, and a remove of the group waits for an import that runs.
* A repeat of a ``source_key`` changes nothing and counts as ``skipped``. A
  message older than ``keep_days`` goes nowhere and counts as ``too_old``.
* A message with ``repeat_edge`` counts as ``skipped`` when the channel held
  an equal message before the call: the same minute, kind and text. An export
  that starts inside a minute cannot tell which of three equal messages it
  holds. It is better to miss a second "ok" than to double it.
* A message of a sender that an admin removed (``chat_admin.forget_sender``)
  goes nowhere and counts as ``skipped``. The table
  ``team_channel_forgotten_senders`` holds the hash of the label or of the
  phone (:func:`sender_hashes`). So a later import, and the live source of
  rung 3, do not bring the messages back (§5.1).
* A long body and a long name are cut, and never refused. A NUL character
  goes, because Postgres cannot store it.
* **No text, name or phone reaches a log.** A log line holds counts and ids.
  The text of a database error holds the values of the statement. So a
  failure raises :class:`IngestError`, which carries none of them, and no
  link to the first error.

Fence: ``tests/unit/test_team_chats_r8.py``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import TYPE_CHECKING, Any

from acb_common import get_logger
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from gateway.team_channels.store import (
    _BOUND_ORG,
    _PHONE_CHARS,
    TeamChannelError,
    _actor,
    _channel_uuid,
    _execute,
    _failure,
    clean_text,
)

if TYPE_CHECKING:
    from gateway.team_channels.whatsapp_export import ParsedMessage

_log = get_logger("gateway.team_channels.ingest")

#: Where a message came from. A later slice adds a value, with a migration.
SOURCES: tuple[str, ...] = ("export", "trial")
KINDS: tuple[str, ...] = ("text", "media", "voice", "system", "deleted")

BATCH = 1000
MAX_BODY = 65_536
MAX_LABEL = 200
MAX_MEDIA_NAME = 255
_MAX_KEY = 255
_MAX_ID = 255
_MAX_TZ = 64
_MAX_DIGITS = 20


def label_key(label: str | None) -> str:
    """The ONE rule that says two labels name one person (§5.1): the label as
    the store cuts it, with no outer space of any kind, casefolded. "Strauß"
    and "STRAUSS" are one key. Only Python computes it, so the delete, the
    insight sweep and the hash cannot differ. An empty key names nobody."""
    return (_opt(label, MAX_LABEL) or "").strip().casefold()


def sender_hashes(label: str | None, address: str | None) -> tuple[str, ...]:
    """The hashes that name a sender in ``team_channel_forgotten_senders``.

    The label part is :func:`label_key`. The
    address is the digits of a phone, as :func:`_digits` gives them. Each part
    has its own prefix, so a label that is all digits never names a phone. The
    table holds a hash, so it holds no name and no phone that a person reads.
    """
    out: list[str] = []
    name = label_key(label)
    if name:
        out.append(f"l:{name}")
    digits = _digits(address)
    if digits:
        out.append(f"a:{digits}")
    return tuple(hashlib.sha256(v.encode("utf-8")).hexdigest() for v in out)


class IngestError(TeamChannelError):
    """The database refused an import. It holds no value of any message."""


@dataclass(frozen=True)
class SourceMessage:
    """One message, as each source gives it. The ``repr`` hides the person and
    the text, so a log of one shows neither."""

    source_key: str
    sent_at: datetime
    kind: str
    sender_label: str | None = field(default=None, repr=False)
    #: A phone, in any form. The store keeps its digits.
    sender_address: str | None = field(default=None, repr=False)
    #: The id of the sender at the provider, such as a WhatsApp LID or a Slack
    #: user id. A LID is never a phone, so it never goes in ``sender_address``.
    sender_id: str | None = field(default=None, repr=False)
    body: str = field(default="", repr=False)
    media_name: str | None = field(default=None, repr=False)
    edited: bool = False
    from_bot: bool = False
    reply_to_key: str | None = None
    #: The key may name another of some equal messages of one minute (TC-1).
    repeat_edge: bool = False


@dataclass(frozen=True)
class IngestCounts:
    """What one call did: ``read`` = ``added`` + ``skipped`` + ``too_old``.

    ``first_sent_at`` and ``last_sent_at`` bound the messages of the call that the store
    holds, which are the added ones and the skipped ones.
    """

    read: int
    added: int
    skipped: int
    too_old: int
    first_sent_at: datetime | None = None
    last_sent_at: datetime | None = None


def from_export(message: ParsedMessage) -> SourceMessage:
    """One message of the export parser (TC-1), as a :class:`SourceMessage`."""
    return SourceMessage(
        source_key=message.key,
        sent_at=message.sent_at,
        kind=message.kind,
        sender_label=message.sender,
        sender_address=message.phone,
        body=message.body,
        media_name=message.media_name,
        edited=message.edited,
        repeat_edge=message.repeat_edge,
    )


#: The channel of the bound org, and the clock of the database. FOR NO KEY
#: UPDATE: an archive waits for it, and so does a second import.
_OPEN_SQL = f"""
SELECT keep_days, now() AS now
  FROM team_channels
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND state = 'active'
   FOR NO KEY UPDATE
"""

#: The ORDER BY makes ``seq`` follow the order of the source, so the messages of
#: one minute keep their order.
_INSERT_SQL = f"""
WITH added AS (
    INSERT INTO team_channel_messages
           (organization_id, channel_id, source, source_key, sent_at, kind,
            sender_label, sender_address, sender_id, body, media_name, edited,
            from_bot, reply_to_key, import_id)
    SELECT {_BOUND_ORG}, CAST(:cid AS uuid), CAST(:source AS text),
           m.source_key, m.sent_at, m.kind, m.sender_label, m.sender_address,
           m.sender_id, m.body, m.media_name, m.edited, m.from_bot,
           m.reply_to_key, CAST(:import_id AS uuid)
      FROM unnest(CAST(:source_key AS text[]), CAST(:sent_at AS timestamptz[]),
                  CAST(:kind AS text[]), CAST(:sender_label AS text[]),
                  CAST(:sender_address AS text[]), CAST(:sender_id AS text[]),
                  CAST(:body AS text[]), CAST(:media_name AS text[]),
                  CAST(:edited AS boolean[]), CAST(:from_bot AS boolean[]),
                  CAST(:reply_to_key AS text[]))
           WITH ORDINALITY
           AS m (source_key, sent_at, kind, sender_label, sender_address,
                 sender_id, body, media_name, edited, from_bot, reply_to_key, n)
     ORDER BY m.n
    ON CONFLICT (organization_id, channel_id, source, source_key) DO NOTHING
    RETURNING 1
)
SELECT count(*) FROM added
"""

#: Which of the minutes, kinds and texts the channel holds already, from any
#: source.
_HELD_SQL = f"""
SELECT e.n
  FROM unnest(CAST(:n AS integer[]), CAST(:at AS timestamptz[]),
              CAST(:kind AS text[]), CAST(:body AS text[])) AS e (n, at, kind, body)
 WHERE EXISTS (
       SELECT 1 FROM team_channel_messages m
        WHERE m.organization_id = {_BOUND_ORG}
          AND m.channel_id = CAST(:cid AS uuid)
          AND m.sent_at >= e.at
          AND m.sent_at < e.at + interval '1 minute'
          AND m.kind = e.kind
          AND m.body = e.body)
"""

#: The senders of the channel that an admin removed (§5.1).
_FORGOTTEN_SQL = f"""
SELECT sender_hash
  FROM team_channel_forgotten_senders
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
"""

_RECORD_SQL = f"""
INSERT INTO team_channel_imports
       (id, organization_id, channel_id, imported_by, tz, read, added, skipped,
        too_old, first_sent_at, last_sent_at)
SELECT CAST(:id AS uuid), c.organization_id, c.id, CAST(:by AS text),
       CAST(:tz AS text), CAST(:read AS integer), CAST(:added AS integer),
       CAST(:skipped AS integer), CAST(:too_old AS integer),
       CAST(:first_sent_at AS timestamptz), CAST(:last_sent_at AS timestamptz)
  FROM team_channels c
 WHERE c.id = CAST(:cid AS uuid)
   AND c.organization_id = {_BOUND_ORG}
   AND c.state = 'active'
RETURNING id
"""

_FORGET_SQL = f"""
UPDATE team_channel_imports
   SET imported_by = NULL
 WHERE organization_id = {_BOUND_ORG}
   AND lower(imported_by) = :email
"""


def _opt(value: str | None, limit: int) -> str | None:
    return (clean_text(value, limit) or None) if value else None


def _digits(address: str | None) -> str | None:
    """The digits of a plain phone, or of a WhatsApp id on ``s.whatsapp.net``.

    The id can carry a device after a ``:``. Each other server gives None: the
    number of a ``@lid`` or a ``@hosted.lid`` is no phone, and it could be the
    phone of another person.
    """
    user, at, server = (address or "").strip().partition("@")
    if at and server.lower() != "s.whatsapp.net":
        return None
    phone = user.partition(":")[0]
    if not _PHONE_CHARS.match(phone):
        return None
    digits = "".join(c for c in phone if c in "0123456789")
    return digits if 0 < len(digits) <= _MAX_DIGITS else None


def _row(m: SourceMessage) -> dict[str, Any]:
    """The columns of one message. A key, a kind or a time that the store
    cannot hold is a fault of the source, and it stops the import."""
    key = clean_text(m.source_key or "", _MAX_KEY + 1)
    if not key or len(key) > _MAX_KEY:
        raise IngestError("bad_key", "a message key has 1 to 255 characters")
    if m.kind not in KINDS:
        raise IngestError("bad_kind", "unknown message kind")
    if m.sent_at.tzinfo is None:
        raise IngestError("bad_time", "a message time needs a time zone")
    return {
        "source_key": key,
        "sent_at": m.sent_at,
        "kind": m.kind,
        "sender_label": _opt(m.sender_label, MAX_LABEL),
        "sender_address": _digits(m.sender_address),
        "sender_id": _opt(m.sender_id, _MAX_ID),
        "body": clean_text(m.body or "", MAX_BODY),
        "media_name": _opt(m.media_name, MAX_MEDIA_NAME),
        "edited": bool(m.edited),
        "from_bot": bool(m.from_bot),
        "reply_to_key": _opt(m.reply_to_key, _MAX_KEY),
        "repeat_edge": bool(m.repeat_edge),
    }


_FIELDS: tuple[str, ...] = (
    "source_key", "sent_at", "kind", "sender_label", "sender_address", "sender_id",
    "body", "media_name", "edited", "from_bot", "reply_to_key",
)


class _Tally:
    """The counts of one call while it runs."""

    def __init__(self, forgotten: frozenset[str] = frozenset()) -> None:
        self.read = self.too_old = self.added = self.forgotten = 0
        self._hashes = forgotten
        self.first_sent_at: datetime | None = None
        self.last_sent_at: datetime | None = None

    def kept(self, messages: Iterable[SourceMessage],
             cutoff: datetime | None) -> Iterator[dict[str, Any]]:
        for message in messages:
            self.read += 1
            row = _row(message)
            at = row["sent_at"]
            if cutoff is not None and at < cutoff:
                self.too_old += 1
                continue
            if self._hashes and not self._hashes.isdisjoint(
                    sender_hashes(row["sender_label"], row["sender_address"])):
                # It counts as skipped: read = added + skipped + too_old.
                self.forgotten += 1
                continue
            if self.first_sent_at is None or at < self.first_sent_at:
                self.first_sent_at = at
            if self.last_sent_at is None or at > self.last_sent_at:
                self.last_sent_at = at
            yield row

    def counts(self) -> IngestCounts:
        return IngestCounts(
            read=self.read, added=self.added,
            skipped=self.read - self.added - self.too_old,
            too_old=self.too_old, first_sent_at=self.first_sent_at, last_sent_at=self.last_sent_at)


_Edge = tuple[datetime, str, str]

#: The most edges that one call asks about. Each one reads the rows of its
#: minute, so a file with a whole history in one minute must not ask for all.
MAX_EDGES = 100


def _edge(row: dict[str, Any]) -> _Edge:
    """The minute, the kind and the text of one message."""
    minute = row["sent_at"].astimezone(UTC).replace(second=0, microsecond=0)
    return minute, row["kind"], row["body"]


async def _without_held_edges(
    db: Any, cid: str, chunk: Iterable[dict[str, Any]], held: dict[_Edge, bool],
) -> list[dict[str, Any]]:
    """*chunk* with no ``repeat_edge`` message that the channel holds already.

    *held* keeps each answer for the whole call. So the rows of an earlier
    batch of this call never count as held. After :data:`MAX_EDGES` edges, a
    message counts by its key only.
    """
    rows = list(chunk)
    asked = dict.fromkeys(_edge(r) for r in rows if r["repeat_edge"])
    new = [e for e in asked if e not in held][:max(MAX_EDGES - len(held), 0)]
    if new:
        found = (await db.execute(text(_HELD_SQL), {
            "cid": cid, "n": list(range(len(new))), "at": [e[0] for e in new],
            "kind": [e[1] for e in new], "body": [e[2] for e in new],
        })).scalars().all()
        hits = set(found)
        held.update({edge: n in hits for n, edge in enumerate(new)})
    return [r for r in rows if not (r["repeat_edge"] and held.get(_edge(r), False))]


async def ingest_messages(
    db: Any,
    channel_id: Any,
    source: str,
    messages: Iterable[SourceMessage],
    *,
    import_id: Any = None,
) -> IngestCounts:
    """Add *messages* to the channel, each one once. The caller gives them in
    the order of the source, oldest first, and the store keeps that order.

    It runs in the caller's tenant session, in the caller's transaction, in
    batches of :data:`BATCH`. ``source`` is one of :data:`SOURCES`.
    ``import_id`` is the id that the caller gives the import, and
    :func:`record_import` takes the same one.

    Raises ``TeamChannelError``: ``bad_source``, and ``no_channel`` for a
    channel that the bound org does not hold or that is removed. Raises
    :class:`IngestError`: ``bad_key``, ``bad_kind``, ``bad_time`` and
    ``ingest_failed``. After a raise the caller must not commit.
    """
    if source not in SOURCES:
        raise TeamChannelError("bad_source", f"unknown source {source!r}")
    cid = _channel_uuid(channel_id)
    iid = None if import_id is None else _channel_uuid(import_id)
    if import_id is not None and iid is None:
        raise TeamChannelError("bad_import", "an import id is a uuid")
    opened = None
    if cid is not None:
        opened = (await db.execute(text(_OPEN_SQL), {"cid": cid})).first()
    if opened is None:
        raise TeamChannelError("no_channel", "the org holds no such active channel")
    keep, now = opened._mapping["keep_days"], opened._mapping["now"]
    cutoff = None if keep is None else now - timedelta(days=int(keep))

    forgotten = frozenset((await db.execute(text(_FORGOTTEN_SQL), {"cid": cid})).scalars().all())
    tally = _Tally(forgotten)
    held: dict[_Edge, bool] = {}
    failed: str | None = None
    try:
        for chunk in batched(tally.kept(messages, cutoff), BATCH):
            rows = await _without_held_edges(db, cid, chunk, held)
            if not rows:
                continue
            values: dict[str, Any] = {f: [row[f] for row in rows] for f in _FIELDS}
            values.update(cid=cid, source=source, import_id=iid)
            tally.added += int((await db.execute(text(_INSERT_SQL), values)).scalar_one())
    except SQLAlchemyError as exc:
        failed = _failure(exc)
    if failed is not None:
        # Outside the `except`, so the new error keeps no link to the old one.
        # A traceback of the old one prints the text of the messages.
        _log.warning("team_chats.ingest_failed", channel_id=cid, import_id=iid,
                     source=source, read=tally.read, error=failed)
        raise IngestError("ingest_failed", "the messages could not be stored")
    counts = tally.counts()
    _log.info("team_chats.ingested", channel_id=cid, import_id=iid, source=source,
              read=counts.read, added=counts.added, skipped=counts.skipped,
              too_old=counts.too_old, forgotten=tally.forgotten)
    return counts


async def record_import(
    db: Any,
    channel_id: Any,
    *,
    import_id: Any,
    imported_by: str,
    tz: str,
    counts: IngestCounts,
) -> None:
    """Write the record of one file, after :func:`ingest_messages` and in the
    same transaction. Raises ``bad_import``, ``bad_tz`` or ``no_channel``."""
    cid, iid = _channel_uuid(channel_id), _channel_uuid(import_id)
    if iid is None:
        raise TeamChannelError("bad_import", "an import id is a uuid")
    if not tz or len(tz) > _MAX_TZ or not tz.isprintable():
        raise TeamChannelError("bad_tz", "a time zone has 1 to 64 characters")
    row = None
    if cid is not None:
        row = (await _execute(db, _RECORD_SQL, {
            "id": iid, "cid": cid, "by": _actor(imported_by), "tz": tz,
            "read": counts.read, "added": counts.added, "skipped": counts.skipped,
            "too_old": counts.too_old, "first_sent_at": counts.first_sent_at,
            "last_sent_at": counts.last_sent_at,
        })).first()
    if row is None:
        raise TeamChannelError("no_channel", "the org holds no such active channel")


async def forget_importer(db: Any, email: str) -> int:
    """Take *email* off each import of the bound org, for the purge of a member
    (``routes/admin/members.purge_member_rows``). The import and its messages
    stay, because the history belongs to the org. Returns the count."""
    who = (email or "").strip().lower()
    if not who:
        return 0
    return int((await _execute(db, _FORGET_SQL, {"email": who})).rowcount or 0)
