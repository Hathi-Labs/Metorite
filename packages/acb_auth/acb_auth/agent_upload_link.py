"""The one-time upload link of ``attach_task_file`` (FORGE-W6).

Spec: ``project-docs/specs/metorite_forge.md`` §11.7.

An outside agent attaches a file to a task in two steps. The MCP tool gives
it one link, and then the shell of the agent sends the bytes. This module
holds the link and its one record in Redis. The agent edge has the door
(``agent_edge/file_upload.py``), and it names no Redis client of its own.

**The link.** ``mul_`` and the base64url of 84 bytes: the organization id (16),
the connection id (16), the end time in Unix seconds (4), 256 random bits
(32) and a tag (16). The tag is the HMAC-SHA256 of the first 68 bytes, under a
key that comes from ``agent_edge_signing_key`` and a label of this module. So
the organization and the connection of a link are values that the server
signed and never a request input (R5). A link that the server did not make,
and a link past its end, cost no slot and no Redis call.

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

**The bytes of a day.** The agents of one organization put at most
:data:`AGENT_BYTES_PER_DAY` on the disk in one day, by the UTC date
(:func:`spend_bytes`). The upload route of the gateway counts each file of a
signed agent right before it writes the file. A person is never counted::

    cc:<org>:agent_upload:d:<yyyy-mm-dd>            2 days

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
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, tenant_redis

_log = get_logger("acb_auth.agent_upload_link")

#: The namespace of both keys in the tenant Redis wrapper.
NAMESPACE = "agent_upload"

#: The life of a link: 10 minutes.
LINK_TTL_S = 600

#: The most links that one connection gets in :data:`LINK_TTL_S`.
LINKS_PER_CONNECTION = 30

#: The most bytes that the agents of one organization put on the disk in one
#: day: 1 GB. The budget of 10 MB for each task holds too.
AGENT_BYTES_PER_DAY = 1024**3

#: The life of the count of a day. Longer than the day, so it never ends early.
DAY_TTL_S = 2 * 24 * 60 * 60

#: The first characters of a link, so a person or a scanner knows what it is.
PREFIX = "mul_"

#: The limit of the Redis acts of one call.
STORE_TIMEOUT_S = 2.0

_LABEL = b"agent-upload-link-v1"
_ID_BYTES = 16
_END_BYTES = 4
_RANDOM_BYTES = 32
_TAG_BYTES = 16
_HEAD_BYTES = 2 * _ID_BYTES + _END_BYTES + _RANDOM_BYTES
#: 84 bytes are 112 base64url characters, with no padding.
_SHAPE = re.compile(r"[A-Za-z0-9_-]{112}")


class StoreUnavailable(Exception):
    """Redis did not answer. The caller gives the busy text."""


@dataclass(frozen=True)
class Link:
    """Whose link it is, as the server signed it."""

    organization_id: str
    connection_id: str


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


def link_tag(signing_key: str, label: bytes, head: bytes) -> bytes:
    """The HMAC-SHA256 of *head* under a key of *label*. Each kind of link has
    its own label, so a link of one kind never passes as another
    (``agent_download_link`` uses it too)."""
    derived = hmac.new(signing_key.encode("utf-8"), label, hashlib.sha256).digest()
    return hmac.new(derived, head, hashlib.sha256).digest()


def _tag(signing_key: str, head: bytes, label: bytes) -> bytes:
    return link_tag(signing_key, label, head)[:_TAG_BYTES]


def make_link(signing_key: str, organization_id: str, connection_id: str, *,
              prefix: str, label: bytes) -> str:
    """A fresh link of *connection_id*, which ends in :data:`LINK_TTL_S`.
    *signing_key* is the one of the edge. Each kind of link passes its own
    *prefix* and *label* (``studio_upload_link`` uses it too)."""
    ends = int(time.time()) + LINK_TTL_S
    head = (uuid.UUID(organization_id).bytes + uuid.UUID(connection_id).bytes
            + ends.to_bytes(_END_BYTES, "big") + secrets.token_bytes(_RANDOM_BYTES))
    raw = head + _tag(signing_key, head, label)
    return prefix + base64.urlsafe_b64encode(raw).decode("ascii")


def new_link(signing_key: str, organization_id: str, connection_id: str) -> str:
    """A fresh link of ``attach_task_file`` (:func:`make_link`)."""
    return make_link(signing_key, organization_id, connection_id,
                     prefix=PREFIX, label=_LABEL)


def open_link(link: object, keys: Iterable[str], *, prefix: str, label: bytes) -> Link | None:
    """Whose link it is, or ``None`` for one that none of *keys* made with
    *prefix* and *label*, and for one past its end.

    The tag is checked first, with ``hmac.compare_digest``. So both ids are
    always ids that the server wrote. The answer says nothing about the
    record: the link may be used."""
    if (not isinstance(link, str) or not link.startswith(prefix)
            or _SHAPE.fullmatch(link[len(prefix):]) is None):
        return None
    try:
        raw = base64.urlsafe_b64decode(link[len(prefix):])
    except (binascii.Error, ValueError):
        return None
    head, tag = raw[:_HEAD_BYTES], raw[_HEAD_BYTES:]
    if not any(hmac.compare_digest(_tag(key, head, label), tag) for key in keys):
        return None
    ends = int.from_bytes(head[2 * _ID_BYTES:2 * _ID_BYTES + _END_BYTES], "big")
    if ends <= time.time():
        return None
    return Link(organization_id=str(uuid.UUID(bytes=head[:_ID_BYTES])),
                connection_id=str(uuid.UUID(bytes=head[_ID_BYTES:2 * _ID_BYTES])))


def read_link(link: object, keys: Iterable[str]) -> Link | None:
    """Whose link of ``attach_task_file`` it is, or ``None`` (:func:`open_link`)."""
    return open_link(link, keys, prefix=PREFIX, label=_LABEL)


# ── The record ──────────────────────────────────────────────────────────────


def _link_key(namespace: str, link: str) -> tenant_redis.TenantKey:
    return tenant_redis.key(namespace, "l", hashlib.sha256(link.encode("ascii")).hexdigest())


async def _within_cap(client: Any, namespace: str, connection_id: str) -> bool:
    """Count one link of *connection_id* in *namespace*. The count always has a life, also
    when an earlier call ended between the ``INCR`` and the ``EXPIRE``."""
    counter = tenant_redis.key(namespace, "n", connection_id)
    count = int(await client.incr(counter))
    if count == 1 or int(await client.ttl(counter)) < 0:
        await client.expire(counter, LINK_TTL_S)
    return count <= LINKS_PER_CONNECTION


async def keep_record(organization_id: str, link: str, record: Mapping[str, Any], *,
                      connection_id: str, namespace: str) -> bool:
    """Store *record* for a new link. ``False`` when the connection already
    got :data:`LINKS_PER_CONNECTION` links of *namespace*, and then nothing is
    stored. Raises :class:`StoreUnavailable`. *organization_id* is the one of
    the token row."""
    value = json.dumps(dict(record), separators=(",", ":"))
    try:
        async with asyncio.timeout(STORE_TIMEOUT_S):
            client = tenant_redis.get_tenant_redis()
            with tenant_redis.organization_scope(organization_id):
                if not await _within_cap(client, namespace, connection_id):
                    return False
                await client.set(_link_key(namespace, link), value, ex=LINK_TTL_S)
    except Exception as exc:
        # The class only: a message of a client can echo a value.
        _log.warning("agent_upload.store_unavailable", act="keep",
                     error=type(exc).__name__, connection_id=connection_id)
        raise StoreUnavailable() from None
    return True


async def keep(organization_id: str, link: str, ticket: Ticket) -> bool:
    """Store the record of a new link of ``attach_task_file`` (:func:`keep_record`)."""
    return await keep_record(organization_id, link, dataclasses.asdict(ticket),
                             connection_id=ticket.connection_id, namespace=NAMESPACE)


def _ticket(raw: Any) -> Ticket | None:
    """The record of a link, or ``None`` for one that this release cannot
    read."""
    try:
        return Ticket(**json.loads(raw))
    except (TypeError, ValueError):
        return None


async def take_record(organization_id: str, link: str, *, namespace: str) -> Any:
    """Spend *link*: the stored text of its record, one time. ``None`` for a
    link that is used, late or unknown. Raises :class:`StoreUnavailable`.

    *organization_id* is the one of :func:`read_link`."""
    try:
        async with asyncio.timeout(STORE_TIMEOUT_S):
            client = tenant_redis.get_tenant_redis()
            with tenant_redis.organization_scope(organization_id):
                return await client.getdel(_link_key(namespace, link))
    except Exception as exc:
        _log.warning("agent_upload.store_unavailable", act="take", error=type(exc).__name__)
        raise StoreUnavailable() from None


async def take(organization_id: str, link: str) -> Ticket | None:
    """Spend a link of ``attach_task_file`` (:func:`take_record`). ``None`` too
    for a record that this release cannot read."""
    raw = await take_record(organization_id, link, namespace=NAMESPACE)
    return None if raw is None else _ticket(raw)


# ── The bytes of a day ──────────────────────────────────────────────────────


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


async def spend_bytes(organization_id: str, size: int) -> bool:
    """Count *size* bytes of a file of an agent of *organization_id* today.

    ``False`` when the day would pass :data:`AGENT_BYTES_PER_DAY`, and then the
    count does not move. Raises :class:`StoreUnavailable`, and the caller then
    writes no file, so an outage never opens the cap. *organization_id* is the
    one of the session, never request input."""
    try:
        async with asyncio.timeout(STORE_TIMEOUT_S):
            client = tenant_redis.get_tenant_redis()
            with tenant_redis.organization_scope(organization_id):
                counter = tenant_redis.key(NAMESPACE, "d", _today())
                total = int(await client.incr(counter, size))
                await client.expire(counter, DAY_TTL_S)
                if total <= AGENT_BYTES_PER_DAY:
                    return True
                await client.decrby(counter, size)
                return False
    except Exception as exc:
        _log.warning("agent_upload.store_unavailable", act="spend",
                     error=type(exc).__name__)
        raise StoreUnavailable() from None


__all__ = [
    "AGENT_BYTES_PER_DAY",
    "LINKS_PER_CONNECTION",
    "LINK_TTL_S",
    "NAMESPACE",
    "PREFIX",
    "Link",
    "StoreUnavailable",
    "Ticket",
    "keep",
    "keep_record",
    "make_link",
    "new_link",
    "open_link",
    "read_link",
    "spend_bytes",
    "take",
    "take_record",
]
