"""The one-time upload link of a Studio app in a zip (STU-CAP-2 slice B1, task 7360).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "STU-CAP-2: a large app over the
MCP".

``studio_push`` and ``studio_check`` take a whole app as one zip in two steps.
The tool gives one link, and then the shell of the agent sends the zip to the
door of the edge (``agent_edge/studio_app_upload.py``).

**The link.** The shape and the rules of ``agent_upload_link``: the organization
and the connection that the server signed, an end after 10 minutes, and 256
random bits. Its prefix is ``msl_`` and its tag has a label of its own. So a
link of this module never opens another door, and no other link opens this one.

**The record.** It is in the tenant Redis wrapper, under a namespace of its own.
So the count of links of a connection is not the count of ``attach_task_file``::

    cc:<org>:agent_studio_upload:l:<sha256 of the link>    600 seconds
    cc:<org>:agent_studio_upload:n:<connection>            600 seconds

:class:`Ticket` holds what the call asked for. No request can change one of
its values (R5). It holds no right: the door reads the connection again, and
the gateway runs each check of a save again.

**One use.** :func:`take` spends the link. **No secret in a log.** No line of
this module or of ``agent_upload_link`` holds a link or a part of one.
"""
from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterable
from dataclasses import dataclass

from acb_auth import agent_upload_link as links
from acb_auth.agent_upload_link import LINK_TTL_S, LINKS_PER_CONNECTION, Link, StoreUnavailable

#: The first characters of a link, so a person or a scanner knows what it is.
PREFIX = "msl_"
#: The namespace of both keys in the tenant Redis wrapper.
NAMESPACE = "agent_studio_upload"
_LABEL = b"agent-studio-app-link-v1"

#: The two acts of a link.
PUSH = "push"
CHECK = "check"


@dataclass(frozen=True)
class Ticket:
    """What one link is for. The door finds it, and no request can change it."""

    connection_id: str
    #: The MCP session key of the call that asked for the link, or ``None``.
    session: str | None
    #: :data:`PUSH` or :data:`CHECK`.
    act: str
    #: The draft that the zip overwrites or checks, or ``None`` for a new app.
    package_id: str | None
    #: The ``tree_sha`` that the push replaces, or ``None``.
    base: str | None
    #: The name of a new draft, or ``None``.
    new_name: str | None
    replace: bool
    size_bytes: int
    #: The lower-case hex SHA-256 that the agent promised.
    sha256: str
    fingerprint: str
    #: The SHA-256 of the ``idempotency_key`` of a push. A check has none.
    key_digest: str | None


def new_link(signing_key: str, organization_id: str, connection_id: str) -> str:
    """A fresh link of *connection_id*, which ends in :data:`LINK_TTL_S`."""
    return links.make_link(signing_key, organization_id, connection_id,
                           prefix=PREFIX, label=_LABEL)


def read_link(link: object, keys: Iterable[str]) -> Link | None:
    """Whose link it is, or ``None`` for a forged link and for a late one."""
    return links.open_link(link, keys, prefix=PREFIX, label=_LABEL)


async def keep(organization_id: str, link: str, ticket: Ticket) -> bool:
    """Store the record of a new link. ``False`` over the count of links of the
    connection. Raises :class:`StoreUnavailable`."""
    return await links.keep_record(organization_id, link, dataclasses.asdict(ticket),
                                   connection_id=ticket.connection_id, namespace=NAMESPACE)


async def take(organization_id: str, link: str) -> Ticket | None:
    """Spend *link*: its record, one time. ``None`` for a link that is used,
    late or unknown, and for a record that this release cannot read. Raises
    :class:`StoreUnavailable`. *organization_id* is the one of :func:`read_link`."""
    raw = await links.take_record(organization_id, link, namespace=NAMESPACE)
    if raw is None:
        return None
    try:
        ticket = Ticket(**json.loads(raw))
    except (TypeError, ValueError):
        return None
    # A push with no key could save twice, so such a record is no record.
    known = ticket.act == CHECK or (ticket.act == PUSH and ticket.key_digest is not None)
    return ticket if known else None


__all__ = [
    "CHECK",
    "LINKS_PER_CONNECTION",
    "LINK_TTL_S",
    "NAMESPACE",
    "PREFIX",
    "PUSH",
    "Link",
    "StoreUnavailable",
    "Ticket",
    "keep",
    "new_link",
    "read_link",
    "take",
]
