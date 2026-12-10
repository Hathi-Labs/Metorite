"""The one-time upload link of ``attach_task_file`` (FORGE-W6).

Spec: ``project-docs/specs/metorite_forge.md`` §11.7.

An outside agent attaches a file to a task in two steps. The MCP tool gives
it one link, and then the shell of the agent sends the bytes. This module
holds the link and its one record in Redis. The agent edge has the door
(``agent_edge/file_upload.py``), and it names no Redis client of its own.

**The link.** ``mul_`` and the base64url of 64 bytes: the organization id (16),
256 random bits (32) and a tag (16). The tag is the HMAC-SHA256 of the first
48 bytes, under a key that comes from ``agent_edge_signing_key`` and a label
of this module. So the organization of a link is a value that the server
signed and never a request input (R5), and a link that the server did not
make costs no Redis call.

**The record.** One key for each link, in the tenant wrapper::

    cc:<org>:agent_upload:l:<sha256 of the link>    600 seconds

The name holds a hash, so nobody can read a link out of the store. The value
holds what the link is for: the connection, its MCP session, the task, the
file name, the size, the SHA-256 when the agent gave one, and the digest of
its ``idempotency_key``. It holds no right. The door reads the connection
again, and the gateway runs each check of a write again.

**One use.** :func:`take` is one ``GETDEL``. Of two uploads with one link,
exactly one gets the record. A second use, a late use and an unknown link all
get ``None``, so the door gives them one answer.

**A thousand links.** A connection gets :data:`LINKS_PER_CONNECTION` links in
:data:`LINK_TTL_S` seconds. This is a cap on the state that one connection
can hold, and not a rate limit (edge rule 8)::

    cc:<org>:agent_upload:n:<connection>            600 seconds

**No secret in a log.** No line here holds a link or a part of one.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import dataclasses
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger, tenant_redis

_log = get_logger("acb_auth.agent_upload_link")

#: The namespace of both keys in the tenant Redis wrapper.
NAMESPACE = "agent_upload"

#: The life of a link: 10 minutes.
LINK_TTL_S = 600

#: The most links that one connection gets in :data:`LINK_TTL_S`.
LINKS_PER_CONNECTION = 30

#: The first characters of a link, so a person or a scanner knows what it is.
PREFIX = "mul_"

#: The limit of the Redis acts of one call.
STORE_TIMEOUT_S = 2.0

_LABEL = b"agent-upload-link-v1"
_ORG_BYTES = 16
_RANDOM_BYTES = 32
_TAG_BYTES = 16
#: 64 bytes are 86 base64url characters with no padding.
_SHAPE = re.compile(re.escape(PREFIX) + r"[A-Za-z0-9_-]{86}")


class StoreUnavailable(Exception):
    """Redis did not answer. The caller gives the busy text."""


@dataclass(frozen=True)
class Ticket:
    """What one link is for. The door finds it, and no request can change it."""

    connection_id: str
    #: The MCP session key of the call that asked for the link (SW-7), or
    #: ``None``. The write fence of SW-16b reads it.
    session: str | None
    task_id: str
    filename: str
    size_bytes: int
    #: The lower-case hex SHA-256 that the agent promised, or ``None``.
    sha256: str | None
    #: The SHA-256 of the ``idempotency_key``, and the fingerprint of the call.
    key_digest: str
    fingerprint: str


# ── The link ────────────────────────────────────────────────────────────────


def _tag(signing_key: str, head: bytes) -> bytes:
    derived = hmac.new(signing_key.encode("utf-8"), _LABEL, hashlib.sha256).digest()
    return hmac.new(derived, head, hashlib.sha256).digest()[:_TAG_BYTES]


def new_link(signing_key: str, organization_id: str) -> str:
    """A fresh link of *organization_id*. *signing_key* is the one of the edge."""
    head = uuid.UUID(organization_id).bytes + secrets.token_bytes(_RANDOM_BYTES)
    raw = head + _tag(signing_key, head)
    return PREFIX + base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def organization_of(link: object, keys: Iterable[str]) -> str | None:
    """The organization of a link that one of *keys* made, or ``None``.

    The tag is checked first, with ``hmac.compare_digest``. So the answer is
    always an organization that the server wrote. It says nothing about the
    record: the link may be used or late."""
    if not isinstance(link, str) or _SHAPE.fullmatch(link) is None:
        return None
    try:
        raw = base64.urlsafe_b64decode(link[len(PREFIX):] + "==")
    except (binascii.Error, ValueError):
        return None
    head, tag = raw[:-_TAG_BYTES], raw[-_TAG_BYTES:]
    if len(head) != _ORG_BYTES + _RANDOM_BYTES:
        return None
    for key in keys:
        if hmac.compare_digest(_tag(key, head), tag):
            return str(uuid.UUID(bytes=head[:_ORG_BYTES]))
    return None


# ── The record ──────────────────────────────────────────────────────────────


def _link_key(link: str) -> tenant_redis.TenantKey:
    return tenant_redis.key(NAMESPACE, "l", hashlib.sha256(link.encode("ascii")).hexdigest())


async def _within_cap(client: Any, connection_id: str) -> bool:
    """Count one link of *connection_id*. The count always has a life, also
    when an earlier call ended between the ``INCR`` and the ``EXPIRE``."""
    counter = tenant_redis.key(NAMESPACE, "n", connection_id)
    count = int(await client.incr(counter))
    if count == 1 or int(await client.ttl(counter)) < 0:
        await client.expire(counter, LINK_TTL_S)
    return count <= LINKS_PER_CONNECTION


async def keep(organization_id: str, link: str, ticket: Ticket) -> bool:
    """Store the record of a new link. ``False`` when the connection already
    got :data:`LINKS_PER_CONNECTION` links, and then nothing is stored.

    Raises :class:`StoreUnavailable`. *organization_id* is the one of the
    token row."""
    value = json.dumps({**dataclasses.asdict(ticket), "ends": time.time() + LINK_TTL_S},
                       separators=(",", ":"))
    try:
        async with asyncio.timeout(STORE_TIMEOUT_S):
            client = tenant_redis.get_tenant_redis()
            with tenant_redis.organization_scope(organization_id):
                if not await _within_cap(client, ticket.connection_id):
                    return False
                await client.set(_link_key(link), value, ex=LINK_TTL_S)
    except Exception as exc:
        # The class only: a message of a client can echo a value.
        _log.warning("agent_upload.store_unavailable", act="keep",
                     error=type(exc).__name__, connection_id=ticket.connection_id)
        raise StoreUnavailable() from None
    return True


def _ticket(raw: Any) -> Ticket | None:
    """The record of a link, or ``None`` for one that ended or that this
    release cannot read."""
    try:
        data = json.loads(raw)
        ends = float(data.pop("ends"))
        found = Ticket(**data)
    except (TypeError, ValueError, KeyError, AttributeError):
        return None
    return found if ends > time.time() else None


async def take(organization_id: str, link: str) -> Ticket | None:
    """Spend *link*: its record, one time. ``None`` for a link that is used,
    late or unknown. Raises :class:`StoreUnavailable`.

    *organization_id* is the answer of :func:`organization_of`."""
    try:
        async with asyncio.timeout(STORE_TIMEOUT_S):
            client = tenant_redis.get_tenant_redis()
            with tenant_redis.organization_scope(organization_id):
                raw = await client.getdel(_link_key(link))
    except Exception as exc:
        _log.warning("agent_upload.store_unavailable", act="take", error=type(exc).__name__)
        raise StoreUnavailable() from None
    return None if raw is None else _ticket(raw)


__all__ = [
    "LINKS_PER_CONNECTION",
    "LINK_TTL_S",
    "NAMESPACE",
    "PREFIX",
    "StoreUnavailable",
    "Ticket",
    "keep",
    "new_link",
    "organization_of",
    "take",
]
