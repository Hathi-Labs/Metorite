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
_HEAD_BYTES = _IDS * 16 + 4
_TAG_BYTES = 18
#: 102 bytes are 136 base64url characters, with no padding.
_SHAPE = re.compile(re.escape(PREFIX) + r"[A-Za-z0-9_-]{136}")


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
    head = b"".join(uuid.UUID(v).bytes for v in astuple(what)) + ends.to_bytes(4, "big")
    raw = head + link_tag(signing_key, _LABEL, head)[:_TAG_BYTES]
    return PREFIX + base64.urlsafe_b64encode(raw).decode("ascii")


def read_link(link: object, keys: Iterable[str]) -> FileLink | None:
    """What *link* opens, or ``None`` for one that none of *keys* made and for
    one past its end. The tag is checked before an id is read."""
    if not isinstance(link, str) or _SHAPE.fullmatch(link) is None:
        return None
    raw = base64.urlsafe_b64decode(link[len(PREFIX):])
    head, tag = raw[:_HEAD_BYTES], raw[_HEAD_BYTES:]
    if not any(hmac.compare_digest(link_tag(key, _LABEL, head)[:_TAG_BYTES], tag)
               for key in keys):
        return None
    if int.from_bytes(head[_IDS * 16:], "big") <= time.time():
        return None
    return FileLink(*(str(uuid.UUID(bytes=head[i * 16:(i + 1) * 16])) for i in range(_IDS)))


__all__ = ["LINK_TTL_S", "PREFIX", "FileLink", "new_link", "read_link"]
