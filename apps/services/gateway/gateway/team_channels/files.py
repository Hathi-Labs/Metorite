"""The photos and the files of a linked WhatsApp group (FILES-1a, task 6748).

Spec: ``project-docs/specs/team_chats.md`` §7.15. Migration 824.

This module is the ONE writer and the ONE reader of ``team_channel_files``.
A trigger writes ``team_channel_file_drops``, and only :func:`forget_drops`
deletes from it.

Rules that must stay true:

* Each call runs in the caller's tenant session. Each statement names the
  bound org beside RLS. Nothing here takes an org from its arguments (R5).
* A message has one row at most, and a second write changes nothing.
* A stored file has one home. The bytes are in the object store, or in
  ``content`` on a box with no bucket. A read asks the row which one.
* **A delete is a statement of its own, after the change that causes it.** A
  statement sees the rows from before its start. So a delete inside the
  UPDATE of the message would miss a file that came in while it waited.
* The type comes from the bytes (:func:`type_of`). A type that a browser can
  run is stored as ``application/octet-stream``, so it only downloads.
* **No log line holds a name, a text, an id of a message or a key.**

Fences: ``tests/unit/test_team_chats_files_r8.py``,
``tests/unit/test_team_chats_files.py``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from acb_common.image_probe import sniff_image_mime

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
        sha256, object_key, content)
SELECT m.organization_id, m.channel_id, m.id, CAST(:state AS text), CAST(:kind AS text),
       CAST(:mime AS text), CAST(:name AS text), CAST(:size AS bigint), CAST(:sha AS text),
       CAST(:key AS text), CAST(:content AS bytea)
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

_DROP_CHANNELS_SQL = f"""
DELETE FROM team_channel_files
 WHERE organization_id = {_BOUND_ORG}
   AND (CAST(:cid AS uuid) IS NULL OR channel_id = CAST(:cid AS uuid))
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

#: The active groups that hold a file, one or each of the org, in one order.
_LOCK_CHANNELS_SQL = f"""
SELECT c.id
  FROM team_channels c
 WHERE c.organization_id = {_BOUND_ORG}
   AND (CAST(:cid AS uuid) IS NULL OR c.id = CAST(:cid AS uuid))
   AND EXISTS (
        SELECT 1 FROM team_channel_files f
         WHERE f.organization_id = c.organization_id
           AND f.channel_id = c.id)
 ORDER BY c.id
   FOR NO KEY UPDATE OF c
"""

_DROPS_SQL = f"""
SELECT object_key
  FROM team_channel_file_drops
 WHERE organization_id = {_BOUND_ORG}
 ORDER BY dropped_at, object_key
 LIMIT CAST(:n AS integer)
"""

_FORGET_DROPS_SQL = f"""
DELETE FROM team_channel_file_drops
 WHERE organization_id = {_BOUND_ORG}
   AND object_key = ANY(CAST(:keys AS text[]))
"""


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


async def lock_channels(db: Any, channel_id: str | None = None) -> None:
    """Lock the group *channel_id*, or each group of the bound org, when it holds
    a file. An unlink and a Disconnect call it FIRST. Each other path locks the
    group before a file, a link or the device. So no two of them wait for each
    other. A group with no file is not locked, so an import holds up neither."""
    await _execute(db, _LOCK_CHANNELS_SQL, {"cid": channel_id})


async def drop_channel(db: Any, channel_id: str) -> int:
    """Delete each file of one group. The messages stay."""
    return int((await _execute(db, _DROP_CHANNELS_SQL, {"cid": channel_id})).rowcount or 0)


async def drop_all(db: Any) -> int:
    """Delete each file of the bound org. The messages stay."""
    return int((await _execute(db, _DROP_CHANNELS_SQL, {"cid": None})).rowcount or 0)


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


async def forget_drops(db: Any, keys: Sequence[str]) -> None:
    """Forget the keys whose object is gone."""
    if keys:
        await _execute(db, _FORGET_DROPS_SQL, {"keys": list(keys)})
