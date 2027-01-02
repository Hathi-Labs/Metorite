"""The download link of a whole Studio app as one zip (STU-CAP-2 slice B2, task 7360).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "STU-CAP-2: a large app over the
MCP".

``studio_pull`` with ``as_zip`` gives one link, and the shell of the agent gets
the zip from the door of the edge (``agent_edge/studio_app_download.py``).

**The link.** The form and the rules of ``agent_download_link``: no record, an end
after 10 minutes, and a tag of the server. So it works again until its end, and a
transfer that broke needs no new link. It signs the organization, the connection,
the draft and the ``tree_sha``, so no request can change one of them (R5). Its
prefix is ``mzl_`` and its tag has a label of its own. So a link of another door
never opens this one, and this link opens no other door.

**It holds no right and gives no write.** The door reads the connection again, and
the gateway runs each check of the read again. **No secret in a log.** This module
logs nothing.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from acb_auth.agent_download_link import LINK_TTL_S, open_seal, seal

#: The first characters of a link, so a person or a scanner knows what it is.
PREFIX = "mzl_"
_LABEL = b"agent-studio-app-zip-link-v1"
#: Three ids of 16 bytes, and the SHA-256 of the tree.
_NAMED_BYTES = 3 * 16 + 32


@dataclass(frozen=True)
class AppLink:
    """What one link opens, as the server signed it."""

    organization_id: str
    connection_id: str
    package_id: str
    #: The lower-case hex ``tree_sha`` of the tool answer. The door sends no other draft.
    tree_sha: str


def new_link(signing_key: str, what: AppLink, ends: int) -> str:
    """The link of *what*, which ends at *ends* in Unix seconds."""
    ids = (what.organization_id, what.connection_id, what.package_id)
    return seal(signing_key,
                b"".join(uuid.UUID(v).bytes for v in ids) + bytes.fromhex(what.tree_sha), ends,
                prefix=PREFIX, label=_LABEL)


def read_link(link: object, keys: Iterable[str]) -> AppLink | None:
    """What *link* opens, or ``None`` for a forged link and for a late one."""
    named = open_seal(link, keys, prefix=PREFIX, label=_LABEL, size=_NAMED_BYTES)
    if named is None:
        return None
    organization_id, connection_id, package_id = (
        str(uuid.UUID(bytes=named[at:at + 16])) for at in (0, 16, 32))
    return AppLink(organization_id, connection_id, package_id, named[48:].hex())


__all__ = ["LINK_TTL_S", "PREFIX", "AppLink", "new_link", "read_link"]
