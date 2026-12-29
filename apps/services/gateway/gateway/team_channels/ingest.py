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

TC-WA-1 (task 4485, D272, §7.10 and §7.12) adds the live source:

* :func:`apply_change` applies an edit or a delete of the live device to its
  target. An edit applies only when its sender is the sender of the target. A
  delete applies from that sender, or with ``by_admin``
  (:func:`admin_delete_erases`). A deleted row has the kind ``deleted`` and
  an empty body.
* This module is the ONE writer of ``team_channel_gaps`` (migration 780):
  :func:`record_gaps` and :func:`close_gaps`.

Fences: ``tests/unit/test_team_chats_r8.py``,
``tests/unit/test_wa_trial_ingest_r8.py``.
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

from gateway.team_channels import files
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
    """The database refused an import. It holds no value of any message.

    ``failure`` is the class and the SQLSTATE of the database error, such as
    ``OperationalError:57014``. It holds no value of the statement.
    """

    def __init__(self, code: str, message: str, failure: str = "") -> None:
        super().__init__(code, message)
        self.failure = failure


#: The SQLSTATE classes of a fault of the data of one row: a data exception
#: (22) and an integrity rule (23). Each other failure is a fault of the
#: database, and a caller may try again later.
_ROW_FAULTS: tuple[str, ...] = ("22", "23")


def row_fault(failure: str) -> bool:
    """True when *failure* (``IngestError.failure``) is a fault of the data of
    one row, and not of the database. The door of the live source answers a
    fault of a row with a 200 and an empty ``stored``, and a fault of the
    database with a 503 (``team_chats.md`` §7.12.2 rule 11)."""
    _, _, state = (failure or "").partition(":")
    return state[:2] in _ROW_FAULTS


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


#: The ``failure`` of a message that the store cannot hold: a fault of the
#: data of one row (SQLSTATE class 22), never of the database.
ROW_INVALID = "InvalidRow:22023"


def _row(m: SourceMessage) -> dict[str, Any]:
    """The columns of one message. A key, a kind or a time that the store
    cannot hold is a fault of the source, and it stops the import."""
    key = clean_text(m.source_key or "", _MAX_KEY + 1)
    if not key or len(key) > _MAX_KEY:
        raise IngestError("bad_key", "a message key has 1 to 255 characters", ROW_INVALID)
    if m.kind not in KINDS:
        raise IngestError("bad_kind", "unknown message kind", ROW_INVALID)
    if m.sent_at.tzinfo is None:
        raise IngestError("bad_time", "a message time needs a time zone", ROW_INVALID)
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


def media_of(m: SourceMessage) -> tuple[str, str] | None:
    """The key and the name of the file of *m*, as the store holds the two.
    None for a message with no named file."""
    name = _opt(m.media_name, MAX_MEDIA_NAME)
    if m.kind != "media" or name is None:
        return None
    return clean_text(m.source_key or "", _MAX_KEY), name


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
        raise IngestError("ingest_failed", "the messages could not be stored", failed)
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


# ── The live source: an edit, a delete and the holes (TC-WA-1) ─────────────

#: What happened in a group goes with its message (D-TCH-9). An UPDATE fires
#: no cascade, so an edit and a delete drop the insights of the old text in
#: the same statement, and the marks go by their cascade. The statement gives
#: the count of the changed rows.
_DROP_INSIGHTS = f""",
dropped AS (
    DELETE FROM team_channel_insights
     WHERE organization_id = {_BOUND_ORG}
       AND channel_id = CAST(:cid AS uuid)
       AND message_id IN (SELECT id FROM changed)
)
SELECT count(*) FROM changed"""

#: The edit of one message of the live source. Only the sender of the target
#: edits it: the same id at the provider, or the same digits of a phone. One
#: person shows as a LID in one message and as a phone in the next. A deleted
#: row stays deleted.
_EDIT_SQL = f"""
WITH changed AS (
UPDATE team_channel_messages
   SET body = CAST(:body AS text), media_name = CAST(:media AS text), edited = true,
       voice_state = NULL
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND source = CAST(:source AS text)
   AND source_key = CAST(:target AS text)
   AND kind <> 'deleted'
   AND ((CAST(:sid AS text) IS NOT NULL AND sender_id = CAST(:sid AS text))
        OR (CAST(:phone AS text) IS NOT NULL AND sender_address = CAST(:phone AS text)))
RETURNING id
){_DROP_INSIGHTS}
"""

#: The delete of one message of the live source: the text goes, and the row
#: stays as a mark. ``:admin`` is the rule of :func:`admin_delete_erases`. A tag
#: of Mira in the message goes too (FO-71b), so nobody answers a deleted one.
_DELETE_SQL = f"""
WITH changed AS (
UPDATE team_channel_messages
   SET kind = 'deleted', body = '', media_name = NULL, voice_state = NULL
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND source = CAST(:source AS text)
   AND source_key = CAST(:target AS text)
   AND (CAST(:admin AS boolean)
        OR (CAST(:sid AS text) IS NOT NULL AND sender_id = CAST(:sid AS text))
        OR (CAST(:phone AS text) IS NOT NULL AND sender_address = CAST(:phone AS text)))
RETURNING id
),
untagged AS (
    DELETE FROM team_channel_tags
     WHERE organization_id = {_BOUND_ORG}
       AND channel_id = CAST(:cid AS uuid)
       AND message_id IN (SELECT id FROM changed)
){_DROP_INSIGHTS}
"""

#: The keys of the source that the channel holds, out of *keys*.
_HELD_KEYS_SQL = f"""
SELECT source_key
  FROM team_channel_messages
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND source = CAST(:source AS text)
   AND source_key = ANY(CAST(:keys AS text[]))
"""

#: The voice notes out of *keys* that nobody tried to read, and who sent each.
_VOICE_WANTED_SQL = f"""
SELECT source_key, sender_id, sender_address
  FROM team_channel_messages
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND source = CAST(:source AS text)
   AND source_key = ANY(CAST(:keys AS text[]))
   AND kind = 'voice'
   AND body = ''
   AND NOT edited
   AND voice_state IS NULL
"""

#: One step of a voice note (``team_chats.md`` §7.11 item 4). The row lock of
#: the UPDATE lets one caller take a step, so a note is paid for once. An edit
#: and a delete clear the state, so the words of the audio never follow them. An
#: edited note never starts again: an edit to an empty text would else let its
#: sender make the org pay for the same note twice.
_VOICE_SQL = f"""
UPDATE team_channel_messages
   SET voice_state = CAST(:to AS text), body = CAST(:body AS text)
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND source = CAST(:source AS text)
   AND source_key = CAST(:key AS text)
   AND kind = 'voice'
   AND body = ''
   AND NOT edited
   AND voice_state IS NOT DISTINCT FROM CAST(:was AS text)
"""

VOICE_STATES: tuple[str, ...] = (
    "working", "done", "empty", "no_credits", "too_long", "failed")

#: One hole for each active channel of the list, in the bound org. A repeat of
#: the same hole changes nothing (``uq_team_channel_gaps_once``).
_GAPS_SQL = f"""
WITH added AS (
    INSERT INTO team_channel_gaps
           (organization_id, channel_id, reason, from_at, to_at, message_key)
    SELECT {_BOUND_ORG}, c.id, CAST(:reason AS text), CAST(:from_at AS timestamptz),
           CAST(:to_at AS timestamptz), CAST(:key AS text)
      FROM team_channels c
     WHERE c.organization_id = {_BOUND_ORG}
       AND c.state = 'active'
       AND c.id = ANY(CAST(:cids AS uuid[]))
    ON CONFLICT (organization_id, channel_id, reason, from_at, to_at, message_key) DO NOTHING
    RETURNING 1
)
SELECT count(*) FROM added
"""

#: A message with the id of an undecryptable hole closes that hole.
_CLOSE_GAPS_SQL = f"""
UPDATE team_channel_gaps
   SET closed_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND reason = 'undecryptable'
   AND closed_at IS NULL
   AND message_key = ANY(CAST(:keys AS text[]))
"""

GAP_REASONS: tuple[str, ...] = ("offline", "undecryptable")
_MAX_GAP_KEY = 200


def admin_delete_erases() -> bool:
    """The rule of a delete with ``by_admin``: a group admin deleted the
    message of another person. Today the text goes, as for a delete of the
    sender (``team_chats.md`` §7.10 item 9). The owner is asked. A change of
    the rule is the one line below."""
    return True


async def lock_open(db: Any, channel_id: Any) -> str:
    """The id of the active channel, under the row lock of an import."""
    cid = _channel_uuid(channel_id)
    if cid is None or (await db.execute(text(_OPEN_SQL), {"cid": cid})).first() is None:
        raise TeamChannelError("no_channel", "the org holds no such active channel")
    return cid


async def _run(db: Any, sql: str, params: dict[str, Any], what: str) -> Any:
    """Run one statement of the live source. A failure raises
    :class:`IngestError`, with no value of the statement."""
    try:
        return await db.execute(text(sql), params)
    except SQLAlchemyError as exc:
        failed = _failure(exc)
    _log.warning("team_chats.live_write_failed", what=what, error=failed)
    raise IngestError("ingest_failed", "the change could not be stored", failed)


async def apply_change(
    db: Any,
    channel_id: Any,
    source: str,
    *,
    op: str,
    target_key: str,
    sender_id: str | None,
    sender_address: str | None,
    by_admin: bool = False,
    body: str = "",
    media_name: str | None = None,
) -> bool:
    """Apply an edit or a delete of the live source to the message
    *target_key* of the channel. True when a row changed.

    An edit applies only when its sender is the sender of the target. A delete
    applies from that sender, or with *by_admin* while
    :func:`admin_delete_erases` holds. The insights of the old text go in the
    same statement (D-TCH-9). ``sender_address`` is a phone: only its
    digits count, and a LID gives none. Raises ``bad_source``, ``bad_op``,
    ``no_channel`` and :class:`IngestError`.
    """
    if source not in SOURCES:
        raise TeamChannelError("bad_source", f"unknown source {source!r}")
    if op not in ("edit", "delete"):
        raise TeamChannelError("bad_op", "a change is an edit or a delete")
    target = clean_text(target_key or "", _MAX_KEY + 1)
    if not target or len(target) > _MAX_KEY:
        return False
    cid = await lock_open(db, channel_id)
    params: dict[str, Any] = {
        "cid": cid, "source": source, "target": target,
        "sid": _opt(sender_id, _MAX_ID), "phone": _digits(sender_address),
    }
    if op == "edit":
        params.update(body=clean_text(body or "", MAX_BODY),
                      media=_opt(media_name, MAX_MEDIA_NAME))
        sql = _EDIT_SQL
    else:
        params["admin"] = bool(by_admin) and admin_delete_erases()
        sql = _DELETE_SQL
    changed = int((await _run(db, sql, params, op)).scalar_one()) > 0
    if changed and op == "delete":
        # The row of the message stays as a mark, so no cascade takes its file
        # (§7.15.4).
        await files.drop_deleted(db, cid, source, target)
    return changed


async def held_keys(db: Any, channel_id: Any, source: str, keys: Iterable[str]) -> set[str]:
    """The keys of *keys* that the channel holds for *source*: what the door
    of the live source answers as ``stored``."""
    wanted = [k for k in dict.fromkeys(keys) if k]
    cid = _channel_uuid(channel_id)
    if not wanted or cid is None:
        return set()
    rows = await _run(db, _HELD_KEYS_SQL, {"cid": cid, "source": source, "keys": wanted}, "held")
    return set(rows.scalars().all())


async def voice_wanted(db: Any, channel_id: Any, source: str, keys: Iterable[str],
                       ) -> dict[str, tuple[str | None, str | None]]:
    """The voice notes of *keys* that nobody tried to read (TC-8b). Each one has
    the id and the phone of its sender, because a key is no proof of a sender."""
    wanted = [k for k in dict.fromkeys(keys) if k]
    cid = _channel_uuid(channel_id)
    if not wanted or cid is None:
        return {}
    rows = await _run(db, _VOICE_WANTED_SQL,
                      {"cid": cid, "source": source, "keys": wanted}, "voice")
    return {key: (sender_id, phone) for key, sender_id, phone in rows.all()}


async def move_voice(db: Any, channel_id: Any, source: str, key: str, *,
                     was: str | None, to: str, words: str = "") -> bool:
    """Move the voice note *key* from the state *was* to *to*. True when this
    call moved it.

    ``None`` to ``working`` is the claim before the paid call. Only ``done``
    carries *words*, and they become the body of the row. A note that a person
    deleted or edited has left the state, so nothing changes.
    """
    if to not in VOICE_STATES or was not in (None, "working") or (to == "done") != bool(words):
        raise TeamChannelError("bad_state", "unknown step of a voice note")
    cid = _channel_uuid(channel_id)
    if cid is None:
        return False
    result = await _run(db, _VOICE_SQL, {
        "cid": cid, "source": source, "key": key, "was": was, "to": to,
        "body": clean_text(words, MAX_BODY)}, "voice")
    return bool(result.rowcount)


async def record_gaps(
    db: Any,
    channel_ids: Iterable[Any],
    *,
    reason: str,
    from_at: datetime,
    to_at: datetime,
    message_key: str = "",
) -> int:
    """Write one hole for each active channel of *channel_ids* in the bound org.
    A repeat of the same hole changes nothing. Gives the count of new rows.

    ``offline`` has an empty key. ``undecryptable`` names the message that did
    not decrypt. Raises ``bad_gap`` and :class:`IngestError`.
    """
    key = message_key or ""
    if reason not in GAP_REASONS or (reason == "offline") != (key == ""):
        raise TeamChannelError("bad_gap", "unknown hole")
    if from_at.tzinfo is None or to_at.tzinfo is None or len(key) > _MAX_GAP_KEY:
        raise TeamChannelError("bad_gap", "a hole has two times with a zone")
    cids = [c for c in (_channel_uuid(x) for x in channel_ids) if c is not None]
    if not cids:
        return 0
    result = await _run(db, _GAPS_SQL, {
        "reason": reason, "from_at": from_at, "to_at": to_at,
        "key": clean_text(key, _MAX_GAP_KEY), "cids": cids}, "gap")
    return int(result.scalar_one())


async def close_gaps(db: Any, channel_id: Any, keys: Iterable[str]) -> int:
    """Close each open ``undecryptable`` hole of the channel whose message is
    in *keys*: the message came after all. Gives the count."""
    wanted = [k for k in dict.fromkeys(keys) if k]
    cid = _channel_uuid(channel_id)
    if not wanted or cid is None:
        return 0
    result = await _run(db, _CLOSE_GAPS_SQL, {"cid": cid, "keys": wanted}, "close_gap")
    return int(result.rowcount or 0)
