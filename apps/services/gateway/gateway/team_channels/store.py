"""The team channel record and its participant list (CH-TEAM-1a, task 2442).

This module is the ONE writer of ``team_channel_participants`` and of
``team_channels.participants_version`` (migration 647).

TC-2a (task 6036, ``project-docs/specs/team_chats.md`` §3) makes it the ONE
writer of the ``team_channels`` row too, and of ``team_channel_readers``:
:func:`create_channel`, :func:`rename_channel`, :func:`set_keep_days`,
:func:`set_readers`, :func:`add_readers`, :func:`remove_readers` and
:func:`archive_channel`. TC-5a (task 6077, §6.2) adds how far the job of
the insights read a group: :func:`move_insight_cursor` and
:func:`fail_insight_batch`. TC-WA-1 (task 4485, D272, §7.12.1) adds the
record of a linked WhatsApp group: :func:`link_whatsapp_group` and
:func:`bind_provider`. A reader list names people,
and never a group (D-TCH-3). Nothing here writes a ``team_channel_policies``
row: a policy rebinds a group for posts, and it must never open the history.
The one read rule of the history is ``chat_read.readable_channels``.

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
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

CHANNEL_KINDS: tuple[str, ...] = ("whatsapp_group", "email", "slack", "teams")
ADDRESS_KINDS: tuple[str, ...] = ("wa_id", "wa_user_id", "email", "slack_user", "teams_user")
SOURCES: tuple[str, ...] = ("maker", "event", "list")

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

#: The periods that an admin may pick, in days (D-TCH-6). None means "until I
#: remove the group".
KEEP_DAYS: tuple[int, ...] = (30, 90, 365)
DEFAULT_KEEP_DAYS = 365

#: The provider id of a group that comes from a file (D-TCH-5). The live
#: source replaces it later.
IMPORT_PREFIX = "import:"
#: The provider id of a removed group: this and the id of the channel.
REMOVED_PREFIX = "removed:"
#: The provider id of a group that an admin linked from the live device
#: (TC-WA-1, §7.12.1): this, the org and the group JID. The index
#: ``uq_team_channels_provider`` holds across tenants, so the org is in the id.
#: Two companies in one group then get two channels, and no error of one names
#: the other.
WAL_PREFIX = "wal:"

_MAX_TITLE = 120


class TeamChannelError(ValueError):
    """A participant write that this module refuses. ``code`` names the rule."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ReaderError(TeamChannelError):
    """A reader list that this module refuses.

    ``emails`` names the people of the refusal, so that a route can show
    them. The message holds no address, because an error handler may log it.
    """

    def __init__(self, code: str, message: str, emails: Iterable[str] = ()) -> None:
        super().__init__(code, message)
        self.emails = tuple(emails)


class TeamStoreError(TeamChannelError):
    """The database refused a statement that holds the address of a member. The
    error holds no value of it, and no link to the error of the database.

    ``failure`` is the class and the SQLSTATE, such as ``IntegrityError:23503``.
    It holds no value of the statement."""

    def __init__(self, code: str, message: str, failure: str = "") -> None:
        super().__init__(code, message)
        self.failure = failure


def _failure(exc: SQLAlchemyError) -> str:
    """The class and the SQLSTATE of a database error. Its text holds the
    values of the statement, so it never leaves the package."""
    state = getattr(getattr(exc, "orig", None), "sqlstate", None)
    return f"{type(exc).__name__}:{state}" if state else type(exc).__name__


async def _execute(db: Any, sql: str, params: dict[str, Any]) -> Any:
    """Run a statement that holds the address of a member. A timeout or a
    refusal raises :class:`TeamStoreError`, which shows no address."""
    try:
        return await db.execute(text(sql), params)
    except SQLAlchemyError as exc:
        failed = _failure(exc)
    # Outside the `except`, so the new error keeps no link to the old one.
    raise TeamStoreError("store_failed", f"the database refused the statement ({failed})",
                         failed)


@dataclass(frozen=True)
class TeamChannel:
    """One row of ``team_channels``, as the bound session reads it.

    ``keep_days`` is how long the org keeps the messages. None means "until a
    person removes the group".
    """

    id: str
    organization_id: str
    kind: str
    provider_id: str | None
    title: str
    created_by: str
    state: str
    participants_version: int
    keep_days: int | None = None


@dataclass(frozen=True)
class ReaderChange:
    """The result of :func:`set_readers`: who came onto the list and who left
    it, by email. A person whose member row the org no longer reads shows as
    the id of that row."""

    channel_id: str
    added: tuple[str, ...]
    removed: tuple[str, ...]


@dataclass(frozen=True)
class RemovedChannel:
    """What :func:`archive_channel` deleted, as counts."""

    channel_id: str
    messages: int
    imports: int
    readers: int
    links: int = 0
    gaps: int = 0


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


_COLUMNS = """id::text AS id, organization_id::text AS organization_id, kind,
       provider_id, title, created_by, state, participants_version, keep_days"""

_RESOLVE_SQL = f"""
SELECT {_COLUMNS}
  FROM team_channels
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
"""
_LOCK_SQL = _RESOLVE_SQL + " FOR UPDATE"

_PAUSE_ANSWERS_SQL = f"""
UPDATE team_channels
   SET answers_paused_at = CASE WHEN CAST(:paused AS boolean) THEN now() END
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:cid AS uuid)
   AND state = 'active'
   AND (answers_paused_at IS NOT NULL) <> CAST(:paused AS boolean)
RETURNING id
"""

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
        keep_days=m["keep_days"],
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


# ── The people of a linked WhatsApp group (FO-77, task 5110) ─────────────────

_LIVE_PEOPLE_SQL = f"""
SELECT id::text AS id, address_kind, address, wa_lid
  FROM team_channel_participants
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND left_at IS NULL
"""
_ADD_PERSON_SQL = """
INSERT INTO team_channel_participants
       (organization_id, channel_id, address_kind, address, wa_lid, source)
VALUES (CAST(:org AS uuid), CAST(:cid AS uuid), :kind, :address, :lid, 'list')
"""
_SET_LID_SQL = f"""
UPDATE team_channel_participants SET wa_lid = :lid
 WHERE id = CAST(:pid AS uuid) AND organization_id = {_BOUND_ORG}
"""
_LEAVE_SQL = f"""
UPDATE team_channel_participants SET left_at = GREATEST(now(), joined_at)
 WHERE id = ANY(CAST(:pids AS uuid[])) AND organization_id = {_BOUND_ORG}
"""
_SET_GUEST_SQL = f"""
UPDATE team_channel_participants
   SET guest_at = CASE WHEN :guest THEN now() END,
       guest_by = CASE WHEN :guest THEN CAST(:by AS uuid) END
 WHERE id = CAST(:pid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND left_at IS NULL
   AND ((guest_at IS NOT NULL) <> :guest OR :again)
RETURNING id
"""
_CLEAR_GUEST_SQL = f"""
UPDATE team_channel_participants SET guest_at = NULL, guest_by = NULL
 WHERE organization_id = {_BOUND_ORG}
   AND guest_at IS NOT NULL
   AND ((address_kind = 'wa_user_id' AND address = CAST(:lid AS text))
        OR wa_lid = CAST(:lid AS text))
"""
_END_GUESTS_SQL = f"""
UPDATE team_channel_participants SET guest_at = NULL, guest_by = NULL
 WHERE organization_id = {_BOUND_ORG}
   AND id = ANY(CAST(:pids AS uuid[]))
"""
_CHANNELS_OF_ROWS_SQL = f"""
SELECT c.id::text
  FROM team_channels c
 WHERE c.organization_id = {_BOUND_ORG}
   AND c.id IN (SELECT p.channel_id FROM team_channel_participants p
                 WHERE p.organization_id = {_BOUND_ORG}
                   AND p.id = ANY(CAST(:pids AS uuid[])))
 ORDER BY c.id
   FOR UPDATE OF c
"""
#: The live channels of the bound org that hold the LID. In the
#: order of the id, so that two matches take their locks in one order.
_CHANNELS_OF_SQL = f"""
SELECT c.id::text AS id
  FROM team_channels c
 WHERE c.organization_id = {_BOUND_ORG}
   AND c.state = 'active'
   AND EXISTS (SELECT 1 FROM team_channel_participants p
                WHERE p.organization_id = c.organization_id
                  AND p.channel_id = c.id
                  AND p.left_at IS NULL
                  AND ((p.address_kind = 'wa_user_id' AND p.address = CAST(:lid AS text))
                       OR p.wa_lid = CAST(:lid AS text)))
 ORDER BY c.id
   FOR UPDATE OF c
"""


async def lock_channel(db: Any, channel_id: str) -> None:
    """Take the lock of the channel. Each writer of a group takes it first."""
    await _lock_channel(db, channel_id)


def whole_people(
    people: Iterable[tuple[str | None, str | None]],
) -> list[tuple[str | None, str | None]]:
    """The *people* in their stored form, each a phone and a LID. Raises
    ``bad_address`` for a person with no address and for an address that the
    store refuses, and ``bad_list`` when two persons share one address: such a
    list does not say who is there."""
    out = list(dict.fromkeys(
        (normalise_address("wa_id", phone) if phone else None,
         normalise_address("wa_user_id", lid) if lid else None) for phone, lid in people))
    if (None, None) in out:
        raise TeamChannelError("bad_address", "a person has a phone or an id")
    for side in ([p for p, _l in out if p], [n for _p, n in out if n]):
        if len(side) != len(set(side)):
            raise TeamChannelError("bad_list", "two persons share one address")
    return out


def _same_person(
    live: list[dict[str, Any]], wanted: list[tuple[str | None, str | None]],
) -> list[dict[str, Any] | None]:
    """The live row of each wanted person, or None for a new person. One row
    goes to one person at most.

    A row holds what the newest list shows, and nothing from an older one. So a
    row stays only for the same phone and the same LID, or when its phone gets
    its first LID. Else the number can have moved to another person: the old row
    ends, with its guest mark.
    """
    rows = {(r["address_kind"], r["address"]): r for r in live}
    out: list[dict[str, Any] | None] = []
    for phone, lid in wanted:
        row = rows.get(("wa_id", phone) if phone else ("wa_user_id", lid))
        if phone and row and row["wa_lid"] and row["wa_lid"] != lid:
            row = None
        out.append(row)
    return out


async def set_people(db: Any, channel_id: Any,
                     people: Iterable[tuple[str | None, str | None]]) -> bool | None:
    """Make the live participants of the channel the *people*, each a phone and
    a LID, of which one can be missing. One person is one row: by the phone, or
    by the LID when WhatsApp shows no phone.

    True when a row changed. Then ``participants_version`` is higher. None when
    the channel does not resolve. The caller gives a WHOLE list only: a person
    who is not on it leaves the channel. Raises as :func:`whole_people` does.
    """
    wanted = whole_people(people)
    cid = _channel_uuid(channel_id)
    channel = await _lock_channel(db, cid) if cid else None
    if channel is None:
        return None
    live = [dict(r._mapping) for r in (await db.execute(
        text(_LIVE_PEOPLE_SQL), {"cid": cid})).all()]
    rows = _same_person(live, wanted)
    kept = {r["id"] for r in rows if r}
    gone = [r["id"] for r in live if r["id"] not in kept]
    changed = bool(gone)
    if gone:
        # First, because a new person can have the address of one who left.
        await db.execute(text(_LEAVE_SQL), {"pids": gone})
    for (phone, lid), row in zip(wanted, rows, strict=True):
        if row is None:
            await db.execute(text(_ADD_PERSON_SQL), {
                "org": channel.organization_id, "cid": cid,
                "kind": "wa_id" if phone else "wa_user_id", "address": phone or lid,
                "lid": lid if phone else None})
            changed = True
        elif phone and lid and row["wa_lid"] != lid:
            await db.execute(text(_SET_LID_SQL), {"pid": row["id"], "lid": lid})
            changed = True
    if changed:
        await _bump(db, channel.id)
    return changed


async def end_guest(db: Any, lid: str) -> None:
    """Take the guest mark off the person in each group. A match does it, so an
    old mark never comes back when the match goes. ``audience.GUEST_SQL`` does
    the same for a verified link."""
    await db.execute(text(_CLEAR_GUEST_SQL), {"lid": lid})


async def end_guests(db: Any, participant_ids: Iterable[str]) -> None:
    """Take the guest mark off each of the rows, and raise the version of their
    channels, which it locks first."""
    pids = list(participant_ids)
    channels = (await db.execute(text(_CHANNELS_OF_ROWS_SQL), {"pids": pids})).scalars().all()
    await db.execute(text(_END_GUESTS_SQL), {"pids": pids})
    await bump_channels(db, channels)


async def set_guest(db: Any, channel_id: Any, participant_id: str, *, guest: bool,
                    by: str | None, again: bool = False) -> bool | None:
    """Mark the live participant as a guest of this ONE channel, or take the
    mark away. *by* is the id of the admin. *again* writes a new mark over an
    old one that says nothing now (``audience.GUEST_SQL``). False for a repeat, and None when
    the channel does not resolve."""
    cid = _channel_uuid(channel_id)
    channel = await _lock_channel(db, cid) if cid else None
    if channel is None:
        return None
    done = (await db.execute(text(_SET_GUEST_SQL), {
        "pid": participant_id, "guest": guest, "by": by, "again": again})).first()
    if done is None:
        return False
    await _bump(db, channel.id)
    return True


async def lock_channels_of(db: Any, lid: str) -> list[str]:
    """Take the lock of each live channel that holds the LID, and
    give their ids. A match changes who a person is in each of them."""
    rows = (await db.execute(text(_CHANNELS_OF_SQL), {"lid": lid})).all()
    return [row._mapping["id"] for row in rows]


async def bump_channels(db: Any, channel_ids: Iterable[str]) -> None:
    """Raise ``participants_version`` of each channel, which the caller locked."""
    for cid in channel_ids:
        await _bump(db, cid)


# ── The record of a team chat (TC-2a, task 6036) ─────────────────────────────
#
# `team_chats.md` §3. Each function below acts on an ACTIVE channel of the
# bound org. An unknown id, a bad id, a channel of another org and a removed
# channel all give None.

_INSERT_CHANNEL_SQL = f"""
INSERT INTO team_channels
       (organization_id, kind, provider_id, title, created_by, keep_days)
VALUES ({_BOUND_ORG}, 'whatsapp_group', :provider, :title, :by, CAST(:keep AS integer))
RETURNING {_COLUMNS}
"""

#: The ``wal:`` id of a group JID in the bound org. The SQL builds it from the
#: bound org, so no caller gives the org (R5).
_WAL_ID = f"'{WAL_PREFIX}' || {_BOUND_ORG}::text || ':' || CAST(:jid AS text)"

#: The active channel of a group JID, under a row lock, so two links of one
#: group take turns.
_WAL_CHANNEL_SQL = f"""
SELECT {_COLUMNS}
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND kind = 'whatsapp_group'
   AND provider_id = {_WAL_ID}
   AND state = 'active'
   FOR UPDATE
"""

_INSERT_WAL_CHANNEL_SQL = f"""
INSERT INTO team_channels
       (organization_id, kind, provider_id, title, created_by, keep_days)
VALUES ({_BOUND_ORG}, 'whatsapp_group', {_WAL_ID}, :title, :by, CAST(:keep AS integer))
RETURNING {_COLUMNS}
"""

#: Only a group from a file moves to the live id. A removed group, a group of
#: the live device and a channel of another kind keep their id.
_BIND_SQL = f"""
UPDATE team_channels
   SET provider_id = {_WAL_ID}, updated_at = now()
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND kind = 'whatsapp_group'
   AND state = 'active'
   AND provider_id LIKE '{IMPORT_PREFIX}%'
RETURNING {_COLUMNS}
"""

_RENAME_SQL = f"""
UPDATE team_channels
   SET title = :title, updated_at = now()
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND state = 'active'
RETURNING {_COLUMNS}
"""

_KEEP_SQL = f"""
UPDATE team_channels
   SET keep_days = CAST(:keep AS integer), updated_at = now()
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND state = 'active'
RETURNING {_COLUMNS}
"""

#: One provider id binds one channel, in any state (migration 647). So a removed
#: group gives its id back, and an admin can add the same group again.
_ARCHIVE_SQL = f"""
UPDATE team_channels
   SET state = 'archived', archived_at = now(), updated_at = now(),
       provider_id = CASE WHEN provider_id IS NOT NULL
                          THEN '{REMOVED_PREFIX}' || id::text END
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND state = 'active'
RETURNING id
"""

#: What a remove takes, in the transaction of the archive. The order is the
#: order of the counts of :class:`RemovedChannel`. TC-WA-1: the links of the
#: live device and the holes go too (§7.12.4 item 13).
_CHILD_TABLES: tuple[str, ...] = (
    "team_channel_messages", "team_channel_imports", "team_channel_readers",
    "team_chat_wa_links", "team_channel_gaps",
)

#: The hashes of the people whose messages an admin removed (TC-L3, §5.1). The
#: channel stays as an archived row, so its foreign key takes none of them.
#: The remove counts them nowhere: the audit row names the three tables above.
_DROP_FORGOTTEN_SQL = f"""
DELETE FROM team_channel_forgotten_senders
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
"""

#: The people of the group (FO-77). Their phones go with the group.
_DROP_PEOPLE_SQL = f"""
DELETE FROM team_channel_participants
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
"""

#: ``app_user`` is read in the bound org by name. A foreign key to it does not
#: name the org, so this statement is what keeps a reader in the org.
#: FOR SHARE: a naming and a change of the member's status take turns. So the
#: naming sees the new status, or :func:`drop_reader` sees the new row.
_PEOPLE_SQL = f"""
SELECT id::text AS id, lower(email) AS email, status
  FROM app_user
 WHERE organization_id = {_BOUND_ORG}
   AND lower(email) = ANY(CAST(:emails AS text[]))
   FOR SHARE
"""
#: The same read with no lock, for a check before a long work.
_PEOPLE_CHECK_SQL = _PEOPLE_SQL.replace("FOR SHARE", "")

_READER_ROWS_SQL = f"""
SELECT r.user_id::text AS id, COALESCE(lower(u.email), r.user_id::text) AS email
  FROM team_channel_readers r
  LEFT JOIN app_user u
         ON u.id = r.user_id
        AND u.organization_id = r.organization_id
 WHERE r.organization_id = {_BOUND_ORG}
   AND r.channel_id = CAST(:cid AS uuid)
 ORDER BY 2
"""

_ADD_READERS_SQL = f"""
INSERT INTO team_channel_readers (organization_id, channel_id, user_id, added_by)
SELECT {_BOUND_ORG}, CAST(:cid AS uuid), u.id, CAST(:by AS text)
  FROM app_user u
 WHERE u.organization_id = {_BOUND_ORG}
   AND u.status = 'active'
   AND u.id = ANY(CAST(:ids AS uuid[]))
ON CONFLICT (organization_id, channel_id, user_id) DO NOTHING
RETURNING user_id::text AS id
"""

#: It asks for no status, so a member who is suspended comes off the list too.
_REMOVE_READERS_SQL = f"""
DELETE FROM team_channel_readers r
 USING app_user u
 WHERE r.organization_id = {_BOUND_ORG}
   AND r.channel_id = CAST(:cid AS uuid)
   AND u.organization_id = r.organization_id
   AND u.id = r.user_id
   AND lower(u.email) = ANY(CAST(:emails AS text[]))
RETURNING lower(u.email) AS email
"""

_DROP_READERS_SQL = f"""
DELETE FROM team_channel_readers
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND user_id = ANY(CAST(:ids AS uuid[]))
"""

_DROP_READER_SQL = f"""
DELETE FROM team_channel_readers
 WHERE organization_id = {_BOUND_ORG}
   AND user_id = CAST(:uid AS uuid)
"""

#: The cursor moves only from the value that the run read before its call. So a
#: stale run and a second run of one batch change nothing (team_chats.md §6.2).
_MOVE_INSIGHTS_SQL = f"""
UPDATE team_channels
   SET insight_seq = CAST(:to AS bigint), insight_tries = 0
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND state = 'active'
   AND insight_seq IS NOT DISTINCT FROM CAST(:was AS bigint)
RETURNING id
"""

_FAIL_INSIGHTS_SQL = f"""
UPDATE team_channels
   SET insight_seq = CASE WHEN insight_tries + 1 >= CAST(:limit AS integer)
                          THEN CAST(:to AS bigint) ELSE insight_seq END,
       insight_tries = CASE WHEN insight_tries + 1 >= CAST(:limit AS integer)
                            THEN 0 ELSE insight_tries + 1 END
 WHERE id = CAST(:cid AS uuid)
   AND organization_id = {_BOUND_ORG}
   AND state = 'active'
   AND insight_seq IS NOT DISTINCT FROM CAST(:was AS bigint)
"""

#: The bad answers that move a group past a batch.
INSIGHT_TRIES = 3


def clean_text(value: str, limit: int) -> str:
    """*value* as Postgres can store it, cut to *limit* characters.

    A NUL character and a lone surrogate break an insert, and an export can
    hold each one. So a NUL goes, and a lone surrogate reads as ``?``.
    """
    return value.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")[:limit]


def _title(title: str) -> str:
    # The NUL goes first. Else a title of NULs and spaces is empty in the table only.
    value = clean_text(title or "", len(title or "")).strip()
    if not value or len(value) > _MAX_TITLE:
        raise TeamChannelError("bad_title", "a title has 1 to 120 characters")
    return value


def _keep(keep_days: int | None) -> int | None:
    if keep_days is None:
        return None
    if isinstance(keep_days, bool) or keep_days not in KEEP_DAYS:
        raise TeamChannelError("bad_keep_days", "the period is 30, 90 or 365 days, or no end")
    return int(keep_days)


def _actor(email: str) -> str:
    value = (email or "").strip().lower()
    if not 3 <= len(value) <= _MAX_ADDRESS or not value.isprintable():
        raise TeamChannelError("bad_actor", "a write names the member who did it")
    return value


def _addresses(emails: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(e.strip().lower() for e in emails if e and e.strip()))


async def _people(db: Any, readers: Iterable[str], *, lock: bool = True) -> dict[str, str]:
    """The ids of the named people, ``{id: email}``. Each one is an active
    member of the bound org. With *lock* each one stays so until the caller's
    transaction ends. Raises :class:`ReaderError` for anyone else and for an
    empty list."""
    wanted = _addresses(readers)
    if not wanted:
        raise ReaderError("no_readers", "a group needs one reader or more")
    # `isprintable` keeps a NUL out of the statement. No address holds one.
    asked = [e for e in wanted if _EMAIL.match(e) and e.isprintable()]
    sql = _PEOPLE_SQL if lock else _PEOPLE_CHECK_SQL
    rows = (await _execute(db, sql, {"emails": asked})).all()
    found = {r._mapping["email"]: r._mapping for r in rows}
    unknown = [e for e in wanted if e not in found]
    if unknown:
        raise ReaderError("unknown_reader", "a reader is not a member of the org", unknown)
    idle = [e for e in wanted if found[e]["status"] != "active"]
    if idle:
        raise ReaderError("inactive_reader", "a reader is not an active member", idle)
    return {found[e]["id"]: e for e in wanted}


async def create_channel(
    db: Any,
    *,
    title: str,
    created_by: str,
    readers: Iterable[str] | None,
    keep_days: int | None = DEFAULT_KEEP_DAYS,
) -> TeamChannel:
    """Make the record of one WhatsApp group that comes from a file.

    The group gets an ``import:`` id, the period and its readers, in the
    caller's transaction. ``readers`` holds emails. ``keep_days`` is one of
    :data:`KEEP_DAYS`, and None means "until I remove the group".

    Raises ``TeamChannelError`` (``bad_title``, ``bad_keep_days``,
    ``bad_actor``) and :class:`ReaderError` (``no_readers``,
    ``unknown_reader``, ``inactive_reader``). Each one comes before the first
    write.

    With ``readers`` None the caller names them with :func:`set_readers` in the
    SAME transaction. A naming locks the row of each member until the commit,
    so an import names the readers after its messages.
    """
    name, keep, by = _title(title), _keep(keep_days), _actor(created_by)
    people = {} if readers is None else await _people(db, readers)
    row = (await _execute(db, _INSERT_CHANNEL_SQL, {
        "provider": f"{IMPORT_PREFIX}{uuid.uuid4()}", "title": name, "by": by, "keep": keep,
    })).one()
    channel = _channel(row)
    if people:
        await _execute(
            db, _ADD_READERS_SQL, {"cid": channel.id, "ids": list(people), "by": by})
    return channel


#: A group JID, as the wire gives it (``contract/v2``). 200 characters at most,
#: so the ``wal:`` id stays under the 255 of migration 647.
_GROUP_JID = re.compile(r"^[^@\s]+@g\.us$")
_MAX_GROUP_JID = 200


def group_jid(value: str) -> str:
    """*value* when it is a group JID. Raises ``bad_group``."""
    raw = value if isinstance(value, str) else ""
    if not _GROUP_JID.match(raw) or len(raw) > _MAX_GROUP_JID:
        raise TeamChannelError("bad_group", "a group id ends in @g.us")
    return raw


async def link_whatsapp_group(
    db: Any,
    *,
    jid: str,
    title: str,
    created_by: str,
    readers: Iterable[str],
    keep_days: int | None = DEFAULT_KEEP_DAYS,
) -> tuple[TeamChannel, bool]:
    """The channel of the group *jid* of the live device, with its readers.

    When an active channel of the group exists (a link again after an
    unlink), it uses that channel, keeps its history, its title and its
    period, and names the new *readers* too. Else it makes the channel with
    the ``wal:`` id. Gives the channel, and True when it is new.

    Raises ``bad_group``, ``bad_title``, ``bad_keep_days``, ``bad_actor`` and
    :class:`ReaderError` before the first write. A link always names one
    reader or more (D271).
    """
    jid, name, keep, by = group_jid(jid), _title(title), _keep(keep_days), _actor(created_by)
    people = await _people(db, readers)
    row = (await _execute(db, _WAL_CHANNEL_SQL, {"jid": jid})).first()
    made = row is None
    if made:
        row = (await _execute(db, _INSERT_WAL_CHANNEL_SQL, {
            "jid": jid, "title": name, "by": by, "keep": keep})).one()
    channel = _channel(row)
    await _execute(db, _ADD_READERS_SQL, {"cid": channel.id, "ids": list(people), "by": by})
    return channel, made


async def bind_provider(
    db: Any, channel_id: Any, *, jid: str, readers: Iterable[str], changed_by: str,
) -> TeamChannel | None:
    """Move a group from a file to the live id of the group *jid*: "Join the
    history from the file" (TC-WA-3). The two sources then fill one record.

    None when the channel is not an active group from a file of the bound org.
    Raises ``linked_elsewhere`` when an active channel holds the live id of
    the group already, and :class:`ReaderError` as :func:`link_whatsapp_group`
    does. The *readers* join the readers of the group.
    """
    jid, by = group_jid(jid), _actor(changed_by)
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    people = await _people(db, readers)
    if (await _execute(db, _WAL_CHANNEL_SQL, {"jid": jid})).first() is not None:
        raise TeamChannelError("linked_elsewhere", "another team chat holds the group")
    row = (await _execute(db, _BIND_SQL, {"cid": cid, "jid": jid})).first()
    if row is None:
        return None
    channel = _channel(row)
    await _execute(db, _ADD_READERS_SQL, {"cid": channel.id, "ids": list(people), "by": by})
    return channel


async def _change(db: Any, sql: str, channel_id: Any, **params: Any) -> TeamChannel | None:
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    row = (await db.execute(text(sql), {"cid": cid, **params})).first()
    return _channel(row) if row is not None else None


async def rename_channel(db: Any, channel_id: Any, title: str) -> TeamChannel | None:
    """Give the channel a new title. Raises ``bad_title``."""
    return await _change(db, _RENAME_SQL, channel_id, title=_title(title))


async def set_keep_days(db: Any, channel_id: Any, keep_days: int | None) -> TeamChannel | None:
    """Set how long the org keeps the messages. Raises ``bad_keep_days``.

    It deletes nothing. The sweep of TC-2b deletes a message that is older
    than the period.
    """
    return await _change(db, _KEEP_SQL, channel_id, keep=_keep(keep_days))


async def set_answers_paused(db: Any, channel_id: Any, *, paused: bool) -> bool:
    """Pause the answers of Mira in one linked WhatsApp group, or end the pause
    (FO-71b). True when that changed something."""
    cid = _channel_uuid(channel_id)
    return cid is not None and (await db.execute(
        text(_PAUSE_ANSWERS_SQL), {"cid": cid, "paused": paused})).first() is not None


async def set_readers(
    db: Any, channel_id: Any, readers: Iterable[str], *, changed_by: str,
) -> ReaderChange | None:
    """Make *readers* the whole reader list of the channel, by email. It is
    for a NEW channel, after its import. A list that is out of date gives a
    removed person the read again, so a change uses :func:`add_readers` and
    :func:`remove_readers`.

    A person who is not in the list loses the read at the next call. Raises
    :class:`ReaderError` as :func:`create_channel` does, and then the list
    stays as it was.
    """
    by = _actor(changed_by)
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    channel = await _lock_channel(db, cid)
    if channel is None or channel.state != "active":
        return None
    people = await _people(db, readers)
    rows = (await db.execute(text(_READER_ROWS_SQL), {"cid": cid})).all()
    before = {r._mapping["id"]: r._mapping["email"] for r in rows}
    gone = [uid for uid in before if uid not in people]
    new = [uid for uid in people if uid not in before]
    if gone:
        await db.execute(text(_DROP_READERS_SQL), {"cid": cid, "ids": gone})
    if new:
        await _execute(db, _ADD_READERS_SQL, {"cid": cid, "ids": new, "by": by})
    return ReaderChange(cid, tuple(sorted(people[u] for u in new)),
                        tuple(sorted(before[u] for u in gone)))


async def check_readers(db: Any, readers: Iterable[str]) -> None:
    """Raise :class:`ReaderError` as a naming of *readers* would. It takes no
    lock, so a naming after it checks again."""
    await _people(db, readers, lock=False)


async def add_readers(
    db: Any, channel_id: Any, readers: Iterable[str], *, added_by: str,
) -> tuple[str, ...]:
    """Name *readers* for an active channel of the bound org, by email. The
    caller resolved the channel. Gives the people who are new on the list.

    It takes no lock on the channel, so it never waits for an import. Raises
    :class:`ReaderError`, and then nobody is new.
    """
    by = _actor(added_by)
    people = await _people(db, readers)
    rows = (await _execute(db, _ADD_READERS_SQL, {
        "cid": str(channel_id), "ids": list(people), "by": by})).all()
    return tuple(sorted(people[r._mapping["id"]] for r in rows))


async def remove_readers(db: Any, channel_id: Any, readers: Iterable[str]) -> tuple[str, ...]:
    """Take *readers* off the list of a channel of the bound org, by email.
    Gives the people who were on it. The last one may go.

    A person whom the admin takes off loses the read at once (§4). So this
    takes no lock on the channel or on a member, and it waits for no import.
    """
    # `isprintable` keeps a NUL out of the statement. No address holds one.
    emails = [e for e in _addresses(readers) if e.isprintable()]
    rows = (await _execute(
        db, _REMOVE_READERS_SQL, {"cid": str(channel_id), "emails": emails})).all()
    return tuple(sorted(r._mapping["email"] for r in rows))


async def drop_reader(db: Any, user_id: str) -> int:
    """Take one member off the reader list of each channel of the bound org.

    ``routes/admin/members.drop_team_chat_reads`` calls it when the status of
    the member changes. Returns the count of channels.
    """
    return int((await db.execute(text(_DROP_READER_SQL), {"uid": user_id})).rowcount or 0)


async def archive_channel(db: Any, channel_id: Any) -> RemovedChannel | None:
    """Remove a group: its messages, its imports, its readers, its links of
    the live device, its holes and its forgotten senders go, and the channel
    reads ``archived``. All of it is in the caller's transaction. A new
    channel can take the provider id of the group.

    The archive comes first, because it takes the row lock that an import
    holds (``ingest.ingest_messages``). So no message comes in after the
    deletes.
    """
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    # Inside the function: that module imports this one.
    from gateway.team_channels import people

    await people.before_group_goes(db, cid)
    if (await db.execute(text(_ARCHIVE_SQL), {"cid": cid})).first() is None:
        return None
    gone: list[int] = []
    for table in _CHILD_TABLES:
        result = await db.execute(text(
            f"DELETE FROM {table} WHERE organization_id = {_BOUND_ORG} "
            "AND channel_id = CAST(:cid AS uuid)"), {"cid": cid})
        gone.append(int(result.rowcount or 0))
    await db.execute(text(_DROP_FORGOTTEN_SQL), {"cid": cid})
    await db.execute(text(_DROP_PEOPLE_SQL), {"cid": cid})
    return RemovedChannel(cid, *gone)


# ── How far the job of the insights read a group (TC-5a, task 6077) ─────────

async def move_insight_cursor(db: Any, channel_id: str, *, was: int | None, to: int) -> bool:
    """Say that the job read the group up to *to*. False, and no change, when
    the group is not active or another run moved it from *was*. The caller
    then writes nothing."""
    return (await db.execute(text(_MOVE_INSIGHTS_SQL), {
        "cid": channel_id, "was": was, "to": to})).first() is not None


async def fail_insight_batch(db: Any, channel_id: str, *, was: int | None, to: int) -> None:
    """Count one bad answer for the batch from *was* to *to*. The one of
    :data:`INSIGHT_TRIES` moves the group past it."""
    await db.execute(text(_FAIL_INSIGHTS_SQL), {
        "cid": channel_id, "was": was, "to": to, "limit": INSIGHT_TRIES})
