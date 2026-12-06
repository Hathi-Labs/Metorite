"""The team channel record and its participant list (CH-TEAM-1a, task 2442).

This module is the ONE writer of ``team_channel_participants`` and of
``team_channels.participants_version`` (migration 645).

Rules that must stay true:

* Each read and write runs in the caller's tenant session. Each statement
  names the bound org beside RLS, not instead of it. Nothing here takes an
  org from its arguments: the org of a write is the org of the channel that
  the bound session resolved.
* A channel of another org never resolves. ``resolve_channel`` returns None,
  and an add or a remove on it changes nothing.
* Each add or remove that changes the list raises ``participants_version`` in
  the same transaction. A repeat add of a live address, or a remove of an
  address that is not in the list, changes nothing and raises nothing.
* An address is normalised before it is stored or compared: digits only for a
  ``wa_id``, lower case for an email.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

CHANNEL_KINDS: tuple[str, ...] = ("whatsapp_group", "email", "slack", "teams")
ADDRESS_KINDS: tuple[str, ...] = ("wa_id", "wa_user_id", "email", "slack_user", "teams_user")
SOURCES: tuple[str, ...] = ("maker", "event")

#: The addresses that each kind of channel can hold.
_KIND_ADDRESSES: dict[str, frozenset[str]] = {
    "whatsapp_group": frozenset({"wa_id", "wa_user_id"}),
    "email": frozenset({"email"}),
    "slack": frozenset({"slack_user"}),
    "teams": frozenset({"teams_user"}),
}

#: The tenant that the session binds, as a uuid. An unbound session reads NULL
#: here, so it matches no row. Same form as ``routes/tasks/settings.py``.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_WA_ID = re.compile(r"^[0-9]{6,20}$")
#: The marks that a phone number may carry around its digits.
_PHONE_CHARS = re.compile(r"^[0-9+()\- ]+$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+$")
_MAX_ADDRESS = 254


class TeamChannelError(ValueError):
    """A participant write that this module refuses. ``code`` names the rule."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class TeamChannel:
    """One row of ``team_channels``, as the bound session reads it."""

    id: str
    organization_id: str
    kind: str
    provider_id: str | None
    title: str
    created_by: str
    state: str
    participants_version: int


@dataclass(frozen=True)
class ParticipantChange:
    """The result of an add or a remove.

    ``changed`` is False for a repeat add or for a remove of an address that is
    not in the list. ``participants_version`` is the value after the call.
    """

    channel_id: str
    address_kind: str
    address: str
    changed: bool
    participants_version: int


def normalise_address(address_kind: str, address: str) -> str:
    """The stored form of *address*. Raises ``TeamChannelError`` for a bad one.

    A ``wa_id`` keeps its digits only, so ``+91 98000 00000`` and
    ``919800000000`` are one address. An email is lower case.
    """
    if address_kind not in ADDRESS_KINDS:
        raise TeamChannelError("bad_address_kind", f"unknown address kind {address_kind!r}")
    raw = (address or "").strip()
    if address_kind == "wa_id":
        if not _PHONE_CHARS.match(raw):
            raise TeamChannelError("bad_address", "a wa_id holds digits only")
        value = re.sub(r"[^0-9]", "", raw)
        if not _WA_ID.match(value):
            raise TeamChannelError("bad_address", "a wa_id has 6 to 20 digits")
        return value
    if address_kind == "email":
        value = raw.lower()
        if len(value) > _MAX_ADDRESS or not _EMAIL.match(value):
            raise TeamChannelError("bad_address", "not an email address")
        return value
    if not raw or len(raw) > _MAX_ADDRESS:
        raise TeamChannelError("bad_address", "an address has 1 to 254 characters")
    return raw


def _channel_uuid(channel_id: Any) -> str | None:
    """The channel id as text, or None when it is no uuid. A bad id never
    reaches the database, so it cannot abort the caller's transaction."""
    try:
        return str(uuid.UUID(str(channel_id)))
    except (TypeError, ValueError, AttributeError):
        return None


_CHANNEL_COLUMNS = """
SELECT id::text AS id, organization_id::text AS organization_id, kind,
       provider_id, title, created_by, state, participants_version
  FROM team_channels
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {bound}
"""

_RESOLVE_SQL = _CHANNEL_COLUMNS.format(bound=_BOUND_ORG)
_LOCK_SQL = _CHANNEL_COLUMNS.format(bound=_BOUND_ORG) + " FOR UPDATE"

_ADD_SQL = """
INSERT INTO team_channel_participants
       (organization_id, channel_id, address_kind, address, source, added_by)
VALUES (CAST(:org AS uuid), CAST(:cid AS uuid), :kind, :address, :source, :added_by)
ON CONFLICT (channel_id, address_kind, address) WHERE left_at IS NULL DO NOTHING
RETURNING id
"""

_REMOVE_SQL = f"""
UPDATE team_channel_participants
   SET left_at = now()
 WHERE channel_id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND address_kind = :kind
   AND address = :address
   AND left_at IS NULL
RETURNING id
"""

_BUMP_SQL = f"""
UPDATE team_channels
   SET participants_version = participants_version + 1,
       updated_at = now()
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
RETURNING participants_version
"""


def _channel(row: Any) -> TeamChannel:
    m = row._mapping
    return TeamChannel(
        id=m["id"],
        organization_id=m["organization_id"],
        kind=m["kind"],
        provider_id=m["provider_id"],
        title=m["title"],
        created_by=m["created_by"],
        state=m["state"],
        participants_version=int(m["participants_version"]),
    )


async def resolve_channel(db: Any, channel_id: Any) -> TeamChannel | None:
    """The channel *channel_id* of the bound org, or None.

    A channel of another org, an unknown id and a bad id all give None.
    """
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    row = (await db.execute(text(_RESOLVE_SQL), {"cid": cid})).first()
    return _channel(row) if row is not None else None


async def _lock_channel(db: Any, cid: str) -> TeamChannel | None:
    """The channel row under FOR UPDATE, so two list changes of one channel
    take turns and each raises the version once."""
    row = (await db.execute(text(_LOCK_SQL), {"cid": cid})).first()
    return _channel(row) if row is not None else None


async def _bump(db: Any, cid: str) -> int:
    return int((await db.execute(text(_BUMP_SQL), {"cid": cid})).scalar_one())


async def add_participant(
    db: Any,
    channel_id: Any,
    *,
    address_kind: str,
    address: str,
    source: str,
    added_by: str | None = None,
) -> ParticipantChange | None:
    """Add one address to the channel. None when the channel does not resolve.

    The insert and the raise of ``participants_version`` run in the caller's
    transaction, so both commit or neither does.
    """
    if source not in SOURCES:
        raise TeamChannelError("bad_source", f"unknown source {source!r}")
    value = normalise_address(address_kind, address)
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    channel = await _lock_channel(db, cid)
    if channel is None:
        return None
    if address_kind not in _KIND_ADDRESSES.get(channel.kind, frozenset()):
        raise TeamChannelError(
            "address_kind_mismatch",
            f"a {channel.kind} channel holds no {address_kind} address",
        )
    by = added_by.strip().lower() if added_by and added_by.strip() else None
    inserted = (await db.execute(text(_ADD_SQL), {
        "org": channel.organization_id, "cid": cid, "kind": address_kind,
        "address": value, "source": source, "added_by": by,
    })).first()
    if inserted is None:
        return ParticipantChange(cid, address_kind, value, False, channel.participants_version)
    return ParticipantChange(cid, address_kind, value, True, await _bump(db, cid))


async def remove_participant(
    db: Any,
    channel_id: Any,
    *,
    address_kind: str,
    address: str,
) -> ParticipantChange | None:
    """Mark one address as gone from the channel. None when the channel does
    not resolve. The row stays, with ``left_at``.

    The update and the raise of ``participants_version`` run in the caller's
    transaction, so both commit or neither does.
    """
    value = normalise_address(address_kind, address)
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    channel = await _lock_channel(db, cid)
    if channel is None:
        return None
    left = (await db.execute(text(_REMOVE_SQL), {
        "cid": cid, "kind": address_kind, "address": value,
    })).first()
    if left is None:
        return ParticipantChange(cid, address_kind, value, False, channel.participants_version)
    return ParticipantChange(cid, address_kind, value, True, await _bump(db, cid))
