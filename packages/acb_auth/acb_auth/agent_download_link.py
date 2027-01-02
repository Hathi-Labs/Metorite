"""The download link of one file of a Studio data backup (STU-MCP S3a-2).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "One link, no stored state".

``studio_export_data`` gives an outside agent one link for each file of a
backup, and the shell of the agent gets the bytes. The agent edge has the door
(``agent_edge/studio_file_download.py``).

**The link.** ``mdl_`` and the base64url of 102 bytes: the organization, the
connection, the app, the backup and the file (16 bytes each), the end time in
Unix seconds (4) and a tag (18). The tag is the HMAC-SHA256 of the first 84
bytes, under a key that comes from ``agent_edge_signing_key`` and a label of
this module. So each id is a value that the server signed and never a request
input (R5). A link of ``agent_upload_link`` never passes here, because its
label, its prefix and its length differ.

**No state.** A link has no record in a store, so it works again until its
end: a transfer that broke needs no new link. It holds no right. The door reads
the connection again, and the gateway runs each check of the read again.

**A second kind of link.** :func:`seal` and :func:`open_seal` hold the form of a
link with no record. ``studio_download_link`` uses them too, with its own prefix
and label (STU-CAP-2 slice B2).

**No secret in a log.** This module logs nothing.
"""
from __future__ import annotations

import base64
import hmac
import re
import time
import uuid
from collections.abc import Iterable
from dataclasses import astuple, dataclass

from acb_auth.agent_upload_link import link_tag

#: The life of a link: 10 minutes.
LINK_TTL_S = 600
#: The first characters of a link, so a person or a scanner knows what it is.
PREFIX = "mdl_"

_LABEL = b"agent-studio-file-link-v1"
_IDS = 5
_END_BYTES = 4
_TAG_BYTES = 18


def seal(signing_key: str, named: bytes, ends: int, *, prefix: str, label: bytes) -> str:
    """A link with no record: *prefix* and the base64url of *named*, the end
    time *ends* and the tag of the two under *label*. The length of *named* must
    make a text with no padding (:func:`open_seal`)."""
    head = named + ends.to_bytes(_END_BYTES, "big")
    raw = head + link_tag(signing_key, label, head)[:_TAG_BYTES]
    return prefix + base64.urlsafe_b64encode(raw).decode("ascii")


def open_seal(link: object, keys: Iterable[str], *, prefix: str, label: bytes,
              size: int) -> bytes | None:
    """The *size* bytes that :func:`seal` signed into *link*, or ``None`` for one
    that none of *keys* made under *label* and for one past its end. The tag is
    checked before a byte is read."""
    chars = (size + _END_BYTES + _TAG_BYTES) * 4 // 3
    if (not isinstance(link, str) or not link.startswith(prefix)
            or re.fullmatch(rf"[A-Za-z0-9_-]{{{chars}}}", link[len(prefix):]) is None):
        return None
    raw = base64.urlsafe_b64decode(link[len(prefix):])
    head, tag = raw[:-_TAG_BYTES], raw[-_TAG_BYTES:]
    if not any(hmac.compare_digest(link_tag(key, label, head)[:_TAG_BYTES], tag)
               for key in keys):
        return None
    if int.from_bytes(head[size:], "big") <= time.time():
        return None
    return head[:size]


@dataclass(frozen=True)
class FileLink:
    """What one link opens, as the server signed it. Each value is a UUID."""

    organization_id: str
    connection_id: str
    package_id: str
    backup_id: str
    file_id: str


def new_link(signing_key: str, what: FileLink, ends: int) -> str:
    """The link of *what*, which ends at *ends* in Unix seconds. *signing_key*
    is the one of the edge."""
    return seal(signing_key, b"".join(uuid.UUID(v).bytes for v in astuple(what)), ends,
                prefix=PREFIX, label=_LABEL)


def read_link(link: object, keys: Iterable[str]) -> FileLink | None:
    """What *link* opens, or ``None`` for one that none of *keys* made and for
    one past its end. The tag is checked before an id is read."""
    named = open_seal(link, keys, prefix=PREFIX, label=_LABEL, size=_IDS * 16)
    if named is None:
        return None
    return FileLink(*(str(uuid.UUID(bytes=named[i * 16:(i + 1) * 16])) for i in range(_IDS)))


__all__ = ["LINK_TTL_S", "PREFIX", "FileLink", "new_link", "open_seal", "read_link", "seal"]
