"""The photos and the files of a linked WhatsApp group (FILES-1a, task 6748).

Spec: ``project-docs/specs/team_chats.md`` §7.15. Migrations 860 and 861.

This module is the ONE writer and the ONE reader of ``team_channel_files``.
A trigger writes ``team_channel_file_drops``, and :func:`drop_key` adds the key
of a put that failed. Only :func:`forget_drops` deletes from it.

Rules that must stay true:

* Each call runs in the caller's tenant session. Each statement names the
  bound org beside RLS. Nothing here takes an org from its arguments (R5).
* A message has one row at most, and a second write changes nothing.
* A stored file has one home. The bytes are in the object store, or in
  ``content`` on a box with no bucket. A read asks the row which one.
* **A delete is a statement of its own, after the change that causes it.** A
  statement sees the rows from before its start. So a delete inside the
  UPDATE of the message would miss a file that came in while it waited.
* **A read takes a** :class:`~gateway.team_channels.chat_read.ReadableChannel`,
  so only a named reader gets a name, a fact or the bytes (§7.15.6). A list and
  the facts of a page never read ``content``.
* The type comes from the bytes (:func:`type_of`). A type that a browser can
  run is stored as ``application/octet-stream``, so it only downloads.
* **No log line holds a name, a text, an id of a message or a key.**

Fences: ``tests/unit/test_team_chats_files_r8.py``,
``tests/unit/test_team_chats_file_types.py``,
``tests/unit/test_team_chats_files_read_r8.py``,
``tests/unit/test_team_chats_files_export_r8.py``.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from acb_common.image_probe import sniff_image_mime

from gateway.team_channels.chat_read import ReadableChannel
from gateway.team_channels.store import _BOUND_ORG, _channel_uuid, _execute, clean_text

#: The slug of the object store, so a key is ``<org>/team-chats/<32 hex>``. The
#: CHECK ``team_channel_files_object_key`` holds the same text.
SLUG = "team-chats"
#: The most bytes of one file (§7.15.3 item 3). The CHECK
#: ``team_channel_files_size`` and the link service hold the same number.
MAX_BYTES = 16 * 1024 * 1024
#: The most bytes of the files of one org, with the bytes in Postgres and with
#: the object store on (§7.15.1 item 3).
ORG_BYTES_POSTGRES = 500 * 1024 * 1024
#: An export stops here with the bytes in Postgres, so the live number keeps
#: its room (§7.15.9 item 9).
EXPORT_BYTES_POSTGRES = 400 * 1024 * 1024
ORG_BYTES_STORE = 5 * 1024 * 1024 * 1024
MAX_NAME = 255
OCTETS = "application/octet-stream"


# ── The type of a file ──────────────────────────────────────────────────────

#: The parts of an Office file, whose names stand in the zip as plain bytes.
_OFFICE: tuple[tuple[bytes, str], ...] = (
    (b"word/document.xml",
     "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    (b"xl/workbook.", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    (b"ppt/presentation.xml",
     "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
)
#: An old Office file is one container for each app. Only the name tells which.
_OLD_OFFICE = {"doc": "application/msword", "xls": "application/vnd.ms-excel",
               "ppt": "application/vnd.ms-powerpoint"}
_TEXT = {"txt": "text/plain", "md": "text/plain", "log": "text/plain", "csv": "text/csv"}
#: The brand of an ISO media file that holds a picture or only sound.
_BRANDS = {b"heic": ("image", "image/heic"), b"heix": ("image", "image/heic"),
           b"mif1": ("image", "image/heic"), b"avif": ("image", "image/avif"),
           b"M4A ": ("audio", "audio/mp4"), b"M4B ": ("audio", "audio/mp4")}


def _is_text(data: bytes) -> bool:
    if b"\0" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def type_of(data: bytes, name: str | None = None) -> tuple[str, str]:
    """The kind and the type of *data*. The end of *name* only picks between
    types that a browser does not run. Unknown bytes are a document of the type
    ``application/octet-stream``."""
    image = sniff_image_mime(data)
    if image is not None:
        return "image", image
    end = (name or "").rpartition(".")[2].lower()
    if data.startswith(b"%PDF-"):
        return "document", "application/pdf"
    if data.startswith(b"PK\x03\x04"):
        office = next((mime for part, mime in _OFFICE if part in data), None)
        return "document", office or "application/zip"
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "document", _OLD_OFFICE.get(end, OCTETS)
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        return _BRANDS.get(brand, ("video", "video/3gpp" if brand[:3] == b"3gp" else "video/mp4"))
    if data.startswith(b"\x1aE\xdf\xa3"):
        return "video", "video/webm"
    if data.startswith(b"OggS"):
        return "audio", "audio/ogg"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "audio", "audio/wav"
    if data.startswith(b"fLaC"):
        return "audio", "audio/flac"
    if data.startswith(b"#!AMR"):
        return "audio", "audio/amr"
    if data[:2] in (b"\xff\xf1", b"\xff\xf9"):
        return "audio", "audio/aac"
    if data.startswith(b"ID3") or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio", "audio/mpeg"
    if end in _TEXT and _is_text(data):
        return "document", _TEXT[end]
    return "document", OCTETS


def clean_name(name: str | None) -> str | None:
    """The name of a file as a label: no control character and no path."""
    text = clean_text(name or "", MAX_NAME)
    text = "".join("_" if c in "/\\" else c for c in text if c.isprintable()).strip()
    return text or None


# ── The rows ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Wanted:
    """One message whose file nobody tried to store."""

    message_id: str
    sender_id: str | None
    sender_address: str | None
    media_name: str | None = field(repr=False)


@dataclass(frozen=True)
class NewFile:
    """The facts of the bytes of one file, before its row."""

    kind: str
    mime: str
    size: int
    sha256: str


def facts(data: bytes, name: str | None) -> NewFile:
    kind, mime = type_of(data, name)
    return NewFile(kind, mime, len(data), hashlib.sha256(data).hexdigest())


_WANTED_SQL = f"""
SELECT m.source_key, m.id::text, m.sender_id, m.sender_address, m.media_name
  FROM team_channel_messages m
 WHERE m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
   AND m.source = CAST(:source AS text)
   AND m.source_key = ANY(CAST(:keys AS text[]))
   AND m.kind = 'media'
   AND NOT EXISTS (
        SELECT 1 FROM team_channel_files f
         WHERE f.organization_id = m.organization_id
           AND f.channel_id = m.channel_id
           AND f.message_id = m.id)
"""

_USED_SQL = f"""
SELECT COALESCE(sum(size_bytes), 0)
  FROM team_channel_files
 WHERE organization_id = {_BOUND_ORG}
"""

#: The row of a file, only for a message that is still there and still media.
_INSERT_SQL = f"""
INSERT INTO team_channel_files
       (organization_id, channel_id, message_id, state, kind, mime, name, size_bytes,
        sha256, object_key, content, sent_at)
SELECT m.organization_id, m.channel_id, m.id, CAST(:state AS text), CAST(:kind AS text),
       CAST(:mime AS text), CAST(:name AS text), CAST(:size AS bigint), CAST(:sha AS text),
       CAST(:key AS text), CAST(:content AS bytea), m.sent_at
  FROM team_channel_messages m
 WHERE m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
   AND m.id = CAST(:mid AS uuid)
   AND m.kind = 'media'
ON CONFLICT (organization_id, channel_id, message_id) DO NOTHING
RETURNING id
"""

_DROP_DELETED_SQL = f"""
DELETE FROM team_channel_files f
 USING team_channel_messages m
 WHERE f.organization_id = {_BOUND_ORG}
   AND f.channel_id = CAST(:cid AS uuid)
   AND m.organization_id = f.organization_id
   AND m.channel_id = f.channel_id
   AND m.id = f.message_id
   AND m.kind = 'deleted'
   AND m.source = CAST(:source AS text)
   AND m.source_key = CAST(:key AS text)
"""

#: The files of the live number only (D275 point 2). A person brought the ones
#: of an export, and they stay with their messages.
_DROP_CHANNELS_SQL = f"""
DELETE FROM team_channel_files f
 USING team_channel_messages m
 WHERE f.organization_id = {_BOUND_ORG}
   AND (CAST(:cid AS uuid) IS NULL OR f.channel_id = CAST(:cid AS uuid))
   AND m.organization_id = f.organization_id
   AND m.channel_id = f.channel_id
   AND m.id = f.message_id
   AND m.source = 'trial'
"""

#: The files with bytes that :data:`_DROP_CHANNELS_SQL` would take, by their group. A
#: row of another state holds no bytes, so nobody loses a file with it. The source comes
#: from one index lookup for each file. A join may read each message of the table.
_LIVE_COUNTS_SQL = f"""
SELECT f.channel_id::text, count(*)
  FROM team_channel_files f
 WHERE f.organization_id = {_BOUND_ORG}
   AND f.state = 'stored'
   AND 'trial' = (
        SELECT m.source FROM team_channel_messages m
         WHERE m.organization_id = f.organization_id
           AND m.channel_id = f.channel_id
           AND m.id = f.message_id)
 GROUP BY f.channel_id
"""

#: The keys that a file names, or that wait as a drop. One statement reads both
#: tables, so a row that goes in the middle never makes its key an orphan.
_NAMED_SQL = f"""
SELECT object_key
  FROM team_channel_files
 WHERE organization_id = {_BOUND_ORG}
   AND object_key = ANY(CAST(:keys AS text[]))
 UNION
SELECT object_key
  FROM team_channel_file_drops
 WHERE organization_id = {_BOUND_ORG}
   AND object_key = ANY(CAST(:keys AS text[]))
"""

_HOLDS_OBJECTS_SQL = f"""
SELECT EXISTS (
    SELECT 1 FROM team_channel_files
     WHERE organization_id = {_BOUND_ORG}
       AND object_key IS NOT NULL)
"""

#: One active group, when it holds a file.
_LOCK_CHANNEL_SQL = f"""
SELECT c.id
  FROM team_channels c
 WHERE c.organization_id = {_BOUND_ORG}
   AND c.id = CAST(:cid AS uuid)
   AND EXISTS (
        SELECT 1 FROM team_channel_files f
         WHERE f.organization_id = c.organization_id
           AND f.channel_id = c.id)
 FOR NO KEY UPDATE OF c
"""

_DROPS_SQL = f"""
SELECT object_key
  FROM team_channel_file_drops
 WHERE organization_id = {_BOUND_ORG}
 ORDER BY dropped_at, object_key
 LIMIT CAST(:n AS integer)
"""

_DROP_KEY_SQL = f"""
INSERT INTO team_channel_file_drops (organization_id, object_key)
VALUES ({_BOUND_ORG}, CAST(:key AS text))
ON CONFLICT DO NOTHING
"""

_FORGET_DROPS_SQL = f"""
DELETE FROM team_channel_file_drops
 WHERE organization_id = {_BOUND_ORG}
   AND object_key = ANY(CAST(:keys AS text[]))
"""


# ── The messages of an export that want their file (FILES-6a, §7.15.9) ───────

#: The most entries of one list.
EXPORT_PAGE = 1000


def export_wanted_sql(*, listed: bool) -> str:
    """The messages of an export with no file that may get one, by their name.
    With *listed* they are the ones of the export that came in now. Else it is
    the one message ``:mid``. The two forms share each condition, so the door
    takes no file that the list would leave out.

    * A name that two messages hold places no file.
    * A sticker, a voice note and a contact card do not come.
    * A message past the period of its group waits for the hourly delete.
    * The live number may hold the same photo, or its delete, in that minute.
      The export then brings no second copy.

    An import just wrote the rows, so the database has no counts of them. Each
    ``NOT IN`` reads its rows one time into a hash, also with a bad guess. A
    ``NOT EXISTS`` read them one time for each message. No column of a
    ``NOT IN`` is ever null. ``IS TRUE`` keeps the list of the export a hash
    too. An ``= ANY(array)`` is one only while the plan knows the array, and a
    connection forgets it after five runs. A hash needs a guess under
    ``work_mem`` times 2, about 149,000 names at 4 MB. An export has 100,000
    messages at most.
    """
    pick = ("""((m.source_key || E'\\n' || m.media_name) IN (
        SELECT unnest(CAST(:media AS text[])))) IS TRUE"""
            if listed else "m.id = CAST(:mid AS uuid)")
    return f"""
SELECT m.id::text, m.media_name
  FROM (SELECT o.id, o.source_key, o.media_name, o.sent_at, o.seq,
               count(*) OVER (PARTITION BY o.media_name) AS same_name
          FROM team_channel_messages o
         WHERE o.organization_id = {_BOUND_ORG}
           AND o.channel_id = CAST(:cid AS uuid)
           AND o.source = 'export'
           AND o.kind = 'media'
           AND o.media_name IS NOT NULL) m
 WHERE {pick}
   AND m.same_name = 1
   AND m.sent_at >= COALESCE((
        SELECT now() - c.keep_days * interval '1 day' FROM team_channels c
         WHERE c.organization_id = {_BOUND_ORG}
           AND c.id = CAST(:cid AS uuid)), '-infinity'::timestamptz)
   AND m.media_name !~* '[.](webp|opus|vcf)$'
   AND m.id NOT IN (
        SELECT f.message_id FROM team_channel_files f
         WHERE f.organization_id = {_BOUND_ORG}
           AND f.channel_id = CAST(:cid AS uuid))
   AND date_trunc('minute', m.sent_at) NOT IN (
        SELECT date_trunc('minute', l.sent_at) FROM team_channel_messages l
         WHERE l.organization_id = {_BOUND_ORG}
           AND l.channel_id = CAST(:cid AS uuid)
           AND l.source = 'trial'
           AND (l.kind = 'deleted' OR l.id IN (
                SELECT f.message_id FROM team_channel_files f
                 WHERE f.organization_id = {_BOUND_ORG}
                   AND f.channel_id = CAST(:cid AS uuid)
                   AND f.state = 'stored')))
 ORDER BY m.sent_at DESC NULLS FIRST, m.seq DESC
 LIMIT CAST(:n AS integer)
"""


async def wanted_of_export(db: Any, channel: ReadableChannel, media: Iterable[tuple[str, str]],
                           ) -> tuple[list[tuple[str, str]], bool]:
    """The message and the name of each file that an export can bring now, the
    newest first, and whether there are more. *media* holds the key and the
    name of each file of that export. A name that comes two times in it brings
    nothing."""
    media = list(media)
    times = Counter(name for _, name in media)
    alone = [(key, name) for key, name in media if times[name] == 1]
    if not alone:
        return [], False
    rows = (await _execute(db, export_wanted_sql(listed=True), {
        "cid": channel.id, "media": [f"{key}\n{name}" for key, name in alone],
        "n": EXPORT_PAGE + 1})).all()
    return [(r[0], r[1]) for r in rows[:EXPORT_PAGE]], len(rows) > EXPORT_PAGE


async def export_target(db: Any, channel: ReadableChannel, message_id: str,
                        ) -> tuple[str, str] | None:
    """The id and the name of the file of the message *message_id*, while it
    still wants one from an export. None for each other message, and for a bad
    id. The id is the one of the row, because a caller can write one id in more
    than one way."""
    mid = _channel_uuid(message_id)
    if mid is None:
        return None
    row = (await _execute(db, export_wanted_sql(listed=False),
                          {"cid": channel.id, "mid": mid, "n": 1})).first()
    return None if row is None else (row[0], row[1])


async def wanted(db: Any, channel_id: Any, source: str, keys: Iterable[str]) -> dict[str, Wanted]:
    """The media messages of *keys* with no row here, by their key. Each one
    has its sender, because a key is no proof of a sender."""
    asked = [k for k in dict.fromkeys(keys) if k]
    cid = _channel_uuid(channel_id)
    if not asked or cid is None:
        return {}
    rows = await _execute(db, _WANTED_SQL, {"cid": cid, "source": source, "keys": asked})
    return {key: Wanted(*rest) for key, *rest in rows.all()}


async def used_bytes(db: Any) -> int:
    """The bytes of each stored file of the bound org."""
    return int((await _execute(db, _USED_SQL, {})).scalar_one())


async def put(db: Any, channel_id: str, message_id: str, state: str, *,
              name: str | None = None, new: NewFile | None = None,
              object_key: str | None = None, content: bytes | None = None) -> bool:
    """Write the row of one message. True when this call wrote it. The caller
    holds the lock of the channel (``ingest.lock_open``)."""
    row = await _execute(db, _INSERT_SQL, {
        "cid": channel_id, "mid": message_id, "state": state, "name": clean_name(name),
        "kind": new.kind if new else None, "mime": new.mime if new else None,
        "size": new.size if new else None, "sha": new.sha256 if new else None,
        "key": object_key, "content": content})
    return row.first() is not None


async def drop_deleted(db: Any, channel_id: Any, source: str, key: str) -> int:
    """Delete the file of the deleted message *key*. Returns the count."""
    result = await _execute(db, _DROP_DELETED_SQL,
                            {"cid": _channel_uuid(channel_id), "source": source, "key": key})
    return int(result.rowcount or 0)


async def lock_channel(db: Any, channel_id: str) -> None:
    """Lock the group *channel_id*, when it holds a file. ``wa_link.unlink_group``
    calls it before it deletes a file. A Disconnect (:func:`drop_all`) takes no lock
    of a group. An ingest and a removal of the group lock the group before a file or
    a link, so none of them waits for an unlink that waits for them.

    The unlink of an admin holds the lock already, for each linked group: its route
    takes ``store.lock_channel`` first, because it also ends the settings of Mira's
    answers. So an import into the group holds up that unlink."""
    await _execute(db, _LOCK_CHANNEL_SQL, {"cid": channel_id})


async def drop_channel(db: Any, channel_id: str) -> int:
    """Delete each file that the live number brought to one group. The messages
    stay, and so does each file of an export."""
    return int((await _execute(db, _DROP_CHANNELS_SQL, {"cid": channel_id})).rowcount or 0)


async def drop_all(db: Any) -> int:
    """Delete each file that the live number brought to the bound org. The messages
    stay, and so does each file of an export. The caller holds no lock on the
    device row: an ingest may hold a file and wait for that row."""
    return int((await _execute(db, _DROP_CHANNELS_SQL, {"cid": None})).rowcount or 0)


async def live_counts(db: Any) -> dict[str, int]:
    """How many files of the live number each group of the bound org holds, by the
    channel. An unlink and a Disconnect delete them. A group with none is absent.
    It reads no flag: an org that left the flag still has its files (§7.15.9). Only a
    route of an admin gives the counts."""
    return {str(r[0]): int(r[1]) for r in (await _execute(db, _LIVE_COUNTS_SQL, {})).all()}


async def named(db: Any, keys: Sequence[str]) -> set[str]:
    """The keys of *keys* that a file names, or that wait as a drop."""
    if not keys:
        return set()
    return {str(r[0]) for r in (await _execute(db, _NAMED_SQL, {"keys": list(keys)})).all()}


async def holds_objects(db: Any) -> bool:
    """True when some file of the bound org is in the object store."""
    return bool((await _execute(db, _HOLDS_OBJECTS_SQL, {})).scalar_one())


async def drops(db: Any, limit: int) -> list[str]:
    """The oldest keys whose row went."""
    return [str(r[0]) for r in (await _execute(db, _DROPS_SQL, {"n": limit})).all()]


async def drop_key(db: Any, key: str) -> None:
    """Give the sweep one key that no row names, and that may have an object."""
    await _execute(db, _DROP_KEY_SQL, {"key": key})


async def forget_drops(db: Any, keys: Sequence[str]) -> None:
    """Forget the keys whose object is gone."""
    if keys:
        await _execute(db, _FORGET_DROPS_SQL, {"keys": list(keys)})


# ── The reads of a named reader (FILES-2, §7.15.6) ──────────────────────────

#: The files of one page of the list.
PAGE = 50
KINDS = ("image", "video", "audio", "document")


@dataclass(frozen=True)
class FileFacts:
    """What a message says of its file. No name, no key and no bytes."""

    id: str
    state: str
    kind: str | None
    mime: str | None
    size: int | None


@dataclass(frozen=True)
class ListedFile:
    """One file of the list. The ``repr`` hides the person and the name."""

    facts: FileFacts
    message_id: str
    sent_at: datetime | None
    sender: str | None = field(repr=False)
    name: str | None = field(repr=False)


@dataclass(frozen=True)
class OpenedFile:
    """The row of one file, for the route that gives its bytes."""

    facts: FileFacts
    name: str | None = field(repr=False)
    object_key: str | None = field(repr=False)
    content: bytes | None = field(repr=False)


_FACTS = "f.id::text, f.state, f.kind, f.mime, f.size_bytes"

_OF_MESSAGES_SQL = f"""
SELECT f.message_id::text, {_FACTS}
  FROM team_channel_files f
 WHERE f.organization_id = {_BOUND_ORG}
   AND f.channel_id = ANY(CAST(:cids AS uuid[]))
   AND f.message_id = ANY(CAST(:mids AS uuid[]))
"""

_OPEN_SQL = f"""
SELECT {_FACTS}, f.name, f.object_key, f.content
  FROM team_channel_files f
 WHERE f.organization_id = {_BOUND_ORG}
   AND f.channel_id = CAST(:cid AS uuid)
   AND f.id = CAST(:fid AS uuid)
"""

_PLACE_SQL = f"""
SELECT f.sent_at, f.id
  FROM team_channel_files f
 WHERE f.organization_id = {_BOUND_ORG}
   AND f.channel_id = CAST(:cid AS uuid)
   AND f.id = CAST(:fid AS uuid)
"""


def list_sql(*, kind: bool = False, after: bool = False, before: bool = False,
             place: bool = False) -> str:
    """One page of the list. The page comes from the index of migration 861, and
    then each file gets the person of its message."""
    also = "".join((
        "\n     AND f.kind = CAST(:kind AS text)" if kind else "",
        "\n     AND f.sent_at >= :after" if after else "",
        "\n     AND f.sent_at < :before" if before else "",
        "\n     AND f.sent_at <= :at AND (f.sent_at < :at OR f.id < CAST(:fid AS uuid))"
        if place else "",
    ))
    return f"""
WITH page AS MATERIALIZED (
  SELECT f.id, f.message_id, f.state, f.kind, f.mime, f.size_bytes, f.name, f.sent_at
    FROM team_channel_files f
   WHERE f.organization_id = {_BOUND_ORG}
     AND f.channel_id = CAST(:cid AS uuid){also}
   ORDER BY f.sent_at DESC NULLS FIRST, f.id DESC NULLS FIRST
   LIMIT CAST(:n AS integer)
)
SELECT {_FACTS}, f.message_id::text, f.sent_at,
       COALESCE(m.sender_label, '+' || m.sender_address), f.name
  FROM page f
  JOIN team_channel_messages m
    ON m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
   AND m.id = f.message_id
 ORDER BY f.sent_at DESC NULLS FIRST, f.id DESC NULLS FIRST
"""


async def of_messages(db: Any, channels: Iterable[ReadableChannel],
                      message_ids: Iterable[str]) -> dict[str, FileFacts]:
    """The file of each message of *message_ids* that has one, by the message."""
    cids, mids = [c.id for c in channels], list(dict.fromkeys(message_ids))
    if not cids or not mids:
        return {}
    rows = await _execute(db, _OF_MESSAGES_SQL, {"cids": cids, "mids": mids})
    return {mid: FileFacts(*rest) for mid, *rest in rows.all()}


async def list_page(
    db: Any, channel: ReadableChannel, *, kind: str | None = None,
    after: datetime | None = None, before: datetime | None = None,
    before_id: str | None = None,
) -> tuple[tuple[ListedFile, ...], bool] | None:
    """The newest files of the group by the time of their message, and whether
    there is one more. *before_id* is the last file of the page before. None when
    the group holds no file with that id."""
    params: dict[str, Any] = {"cid": channel.id, "n": PAGE + 1}
    if before_id is not None:
        fid = _channel_uuid(before_id)
        row = None if fid is None else (await _execute(
            db, _PLACE_SQL, {"cid": channel.id, "fid": fid})).first()
        if row is None:
            return None
        params.update(at=row[0], fid=row[1])
    params.update({k: v for k, v in (("kind", kind), ("after", after), ("before", before))
                   if v is not None})
    sql = list_sql(kind=kind is not None, after=after is not None, before=before is not None,
                   place=before_id is not None)
    rows = (await _execute(db, sql, params)).all()
    found = tuple(ListedFile(FileFacts(*r[:5]), *r[5:]) for r in rows[:PAGE])
    return found, len(rows) > PAGE


async def open_file(db: Any, channel: ReadableChannel, file_id: str) -> OpenedFile | None:
    """One file of the group, with its bytes when they are in the row. None for
    an unknown id, and for a file of another group."""
    fid = _channel_uuid(file_id)
    if fid is None:
        return None
    row = (await _execute(db, _OPEN_SQL, {"cid": channel.id, "fid": fid})).first()
    return None if row is None else OpenedFile(FileFacts(*row[:5]), *row[5:])
