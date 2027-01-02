"""The linked WhatsApp device of an org and the groups that it links
(TC-WA-1, task 4485, D272).

Spec: ``project-docs/specs/team_chats.md`` §7.12. Migration 780.

This module is the ONE writer of ``team_chat_wa_devices`` and of
``team_chat_wa_links``. ``store.py`` writes the channel of a group
(:func:`store.link_whatsapp_group`, :func:`store.bind_provider`), and
``ingest.py`` writes the messages and the holes.

Rules that must stay true:

* Each call runs in the caller's tenant session. Each statement names the
  bound org beside RLS. Nothing here takes an org from its arguments (R5).
* **One device for each org.** A pairing of one admin holds the row. A second
  admin gets ``pairing_by_other`` and starts nothing, until the pairing is
  :data:`PAIRING_STALE_S` seconds old.
* **The order of a new device** (§7.12.2 rule 10). ``paired`` stores the JID
  only on a row in the state ``pairing``. With no such row it stores nothing,
  and the door still answers a signed 200. ``connected`` makes the row of an
  org with none, or fixes a row that holds no live device, with the JID of
  the body. Each other event changes the row only when the JID of the body is
  the JID of the row.
* **A link names a person and a notice.** With no reader or no confirmed
  notice, there is no link (§7.10 item 7).
* A member is a row of ``app_user`` in the bound org. The member comes from
  the session of the caller, never from a request field.
* **No log line and no audit row holds a group JID, a title, a name of a
  number or a QR code.**

Fences: ``tests/unit/test_wa_connect_r8.py``,
``tests/unit/test_wa_trial_ingest_r8.py``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from acb_common import get_logger
from sqlalchemy import text

from gateway.team_channels import files, store
from gateway.team_channels.store import (
    _BOUND_ORG,
    TeamChannel,
    TeamChannelError,
    _channel_uuid,
    _execute,
    clean_text,
)

_log = get_logger("gateway.team_channels.wa_link")

#: The states of a device row (migration 780).
STATES: tuple[str, ...] = ("pairing", "connected", "disconnected", "logged_out", "banned")
#: The events of the service (``contract/v2/event.schema.json``).
EVENTS: tuple[str, ...] = ("paired", "connected", "disconnected", "logged_out", "banned")
#: A pairing older than this is over: WhatsApp gives a QR for a few minutes
#: only. Another admin may then start a new one.
PAIRING_STALE_S = 600
#: When the service holds no pairing, a pairing row older than this is over.
#: It is longer than ``wa_control.TIMEOUT_S``, so the start of a pairing that
#: still waits for the answer of the service stays (TC-WA-3).
PAIRING_GRACE_S = 30
_MAX_NAME = 100
_MAX_DEVICE = 255


class WaLinkError(TeamChannelError):
    """A write that this module refuses. ``code`` names the rule:
    ``pairing_by_other``, ``exists``, ``no_notice``, ``linked``,
    ``not_member`` or ``no_channel``."""


@dataclass(frozen=True)
class OpenGap:
    """One open hole of a linked group, for the status of the page."""

    channel_id: str
    reason: str
    from_at: datetime
    to_at: datetime


@dataclass(frozen=True)
class DeviceStatus:
    """The device of the bound org, as the page shows it. ``state`` is
    ``none`` when the org has no device row. ``mine`` is True for the member
    who started the pairing that runs, and ``pairing_by_other`` for each other
    member. The QR comes from the service, never from here."""

    state: str
    display_name: str = ""
    last_message_at: datetime | None = None
    mine: bool = False
    pairing_by_other: bool = False
    open_gaps: tuple[OpenGap, ...] = field(default=())


@dataclass(frozen=True)
class Linked:
    """The result of :func:`link_group`. It holds no JID and no title."""

    channel_id: str
    link_id: str
    created: bool
    joined: bool
    readers: int


_MEMBER_SQL = f"""
SELECT id::text
  FROM app_user
 WHERE organization_id = {_BOUND_ORG}
   AND lower(email) = :email
   AND status = 'active'
"""

_DEVICE_COLUMNS = """id::text AS id, state, display_name, device_jid,
       started_by::text AS started_by, last_message_at, state_changed_at,
       (now() - state_changed_at) > make_interval(secs => CAST(:stale AS integer)) AS stale"""

_DEVICE_SQL = f"""
SELECT {_DEVICE_COLUMNS}
  FROM team_chat_wa_devices
 WHERE organization_id = {_BOUND_ORG}
"""
_LOCK_DEVICE_SQL = _DEVICE_SQL + " FOR UPDATE"

_INSERT_PAIRING_SQL = f"""
INSERT INTO team_chat_wa_devices (organization_id, state, started_by)
VALUES ({_BOUND_ORG}, 'pairing', CAST(:uid AS uuid))
ON CONFLICT (organization_id) DO NOTHING
RETURNING id::text
"""

#: A new pairing forgets the JID and the name of the device before it.
_RESTART_PAIRING_SQL = f"""
UPDATE team_chat_wa_devices
   SET state = 'pairing', device_jid = NULL, display_name = '',
       started_by = CAST(:uid AS uuid), state_changed_at = now()
 WHERE organization_id = {_BOUND_ORG}
"""

_REFRESH_PAIRING_SQL = f"""
UPDATE team_chat_wa_devices
   SET state_changed_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND state = 'pairing'
   AND started_by = CAST(:uid AS uuid)
"""

_INSERT_CONNECTED_SQL = f"""
INSERT INTO team_chat_wa_devices (organization_id, state, display_name, device_jid)
VALUES ({_BOUND_ORG}, 'connected', :name, :device)
ON CONFLICT (organization_id) DO NOTHING
RETURNING id::text
"""

_PAIRED_SQL = f"""
UPDATE team_chat_wa_devices
   SET device_jid = :device
 WHERE organization_id = {_BOUND_ORG}
   AND state = 'pairing'
RETURNING id
"""

_STATE_SQL = f"""
UPDATE team_chat_wa_devices
   SET state = :state,
       display_name = COALESCE(CAST(:name AS text), display_name),
       state_changed_at = CASE WHEN state = :state THEN state_changed_at ELSE now() END
 WHERE organization_id = {_BOUND_ORG}
   AND device_jid = :device
RETURNING id
"""

#: ``connected`` fixes a row that holds no live device: the JID of a row in
#: ``pairing`` whose ``paired`` did not arrive, or of a row that a logout, a
#: ban or a Disconnect ended. A connected row of another JID stays as it is.
_FIX_CONNECTED_SQL = f"""
UPDATE team_chat_wa_devices
   SET state = 'connected', device_jid = :device,
       display_name = COALESCE(CAST(:name AS text), display_name),
       state_changed_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND (state <> 'connected' OR device_jid IS NULL)
   AND device_jid IS DISTINCT FROM :device
RETURNING id
"""

_TOUCH_SQL = f"""
UPDATE team_chat_wa_devices
   SET last_message_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND device_jid = :device
"""

_DISCONNECT_SQL = f"""
UPDATE team_chat_wa_devices
   SET state = 'disconnected', device_jid = NULL, state_changed_at = now()
 WHERE organization_id = {_BOUND_ORG}
RETURNING id
"""

#: The end of a pairing that runs: the cancel of its admin, a failed start, or
#: a pairing that the service ended and whose time ran out. The row then reads
#: ``disconnected``, with no JID, so another admin may start one.
_END_PAIRING_SQL = f"""
UPDATE team_chat_wa_devices
   SET state = 'disconnected', device_jid = NULL, started_by = NULL,
       state_changed_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND state = 'pairing'
   AND (CAST(:uid AS uuid) IS NULL OR started_by = CAST(:uid AS uuid))
   AND (NOT CAST(:stale AS boolean)
        OR (now() - state_changed_at) > make_interval(secs => CAST(:secs AS integer)))
RETURNING id
"""

_DEVICE_IS_SQL = f"""
SELECT 1
  FROM team_chat_wa_devices
 WHERE organization_id = {_BOUND_ORG}
   AND device_jid = :device
"""

_IS_LINKED_SQL = f"""
SELECT 1
  FROM team_chat_wa_links
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND unlinked_at IS NULL
"""
_PAUSE_ANSWERS_SQL = f"""
UPDATE team_chat_wa_devices
   SET answers_paused_at = CASE WHEN CAST(:paused AS boolean) THEN now() END
 WHERE organization_id = {_BOUND_ORG}
   AND (answers_paused_at IS NOT NULL) <> CAST(:paused AS boolean)
RETURNING id
"""

#: The channel of an open link, when the channel is active.
#: The time of an ask is always after the last one, also when the clock steps back.
_PEOPLE_ASK_SQL = f"""
SELECT l.group_jid,
       GREATEST(clock_timestamp(), l.linked_at,
                l.people_asked_at + interval '1 microsecond') AS at
  FROM team_chat_wa_links l
  JOIN team_channels c
    ON c.organization_id = l.organization_id
   AND c.id = l.channel_id
 WHERE l.organization_id = {_BOUND_ORG}
   AND l.channel_id = CAST(:cid AS uuid)
   AND l.unlinked_at IS NULL
   AND c.state = 'active'
"""
_PEOPLE_HEARD_SQL = f"""
UPDATE team_chat_wa_links
   SET people_asked_at = :at, people_whole = :whole
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
   AND unlinked_at IS NULL
   AND linked_at <= :at
   AND (people_asked_at IS NULL OR people_asked_at < :at)
RETURNING id
"""
_LINKED_SQL = f"""
SELECT l.channel_id::text
  FROM team_chat_wa_links l
  JOIN team_channels c
    ON c.organization_id = l.organization_id
   AND c.id = l.channel_id
 WHERE l.organization_id = {_BOUND_ORG}
   AND l.unlinked_at IS NULL
   AND c.state = 'active'
"""

#: The channel and the open link of one group (FILES-1a, §7.15.3).
_OPEN_LINK_SQL = _LINKED_SQL.replace(
    "SELECT l.channel_id::text", "SELECT l.channel_id::text, l.id::text", 1
) + " AND l.group_jid = :jid"

_WAL_OF_ORG = f"'{store.WAL_PREFIX}' || {_BOUND_ORG}::text || ':'"
_KEPT_SQL = f"""
SELECT substr(c.provider_id, length({_WAL_OF_ORG}) + 1), c.id::text
  FROM team_channels c
 WHERE c.organization_id = {_BOUND_ORG}
   AND c.kind = 'whatsapp_group'
   AND c.state = 'active'
   AND starts_with(c.provider_id, {_WAL_OF_ORG})
   AND NOT EXISTS (
       SELECT 1 FROM team_chat_wa_links l
        WHERE l.organization_id = c.organization_id
          AND l.channel_id = c.id
          AND l.unlinked_at IS NULL)
"""

_INSERT_LINK_SQL = f"""
INSERT INTO team_chat_wa_links
       (organization_id, channel_id, group_jid, linked_by, notice_confirmed_at)
VALUES ({_BOUND_ORG}, CAST(:cid AS uuid), :jid, CAST(:uid AS uuid), now())
ON CONFLICT (organization_id, group_jid) WHERE unlinked_at IS NULL DO NOTHING
RETURNING id::text
"""

_UNLINK_SQL = f"""
UPDATE team_chat_wa_links
   SET unlinked_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND group_jid = :jid
   AND unlinked_at IS NULL
RETURNING channel_id::text
"""

_OPEN_GAPS_SQL = f"""
SELECT g.channel_id::text AS channel_id, g.reason, g.from_at, g.to_at
  FROM team_channel_gaps g
  JOIN team_chat_wa_links l
    ON l.organization_id = g.organization_id
   AND l.channel_id = g.channel_id
   AND l.unlinked_at IS NULL
 WHERE g.organization_id = {_BOUND_ORG}
   AND g.closed_at IS NULL
 ORDER BY g.from_at DESC
 LIMIT 50
"""

_FORGET_DEVICE_SQL = f"""
UPDATE team_chat_wa_devices
   SET started_by = NULL
 WHERE organization_id = {_BOUND_ORG}
   AND started_by = CAST(:uid AS uuid)
"""

_FORGET_LINKS_SQL = f"""
UPDATE team_chat_wa_links
   SET linked_by = NULL
 WHERE organization_id = {_BOUND_ORG}
   AND linked_by = CAST(:uid AS uuid)
"""


async def _member(db: Any, email: str) -> str:
    """The id of the active member *email* of the bound org."""
    who = (email or "").strip().lower()
    row = None
    if who and who.isprintable():
        row = (await _execute(db, _MEMBER_SQL, {"email": who})).first()
    if row is None:
        raise WaLinkError("not_member", "the caller is not an active member")
    return str(row[0])


def _device(raw: str) -> str:
    value = raw if isinstance(raw, str) else ""
    if not value or len(value) > _MAX_DEVICE or not value.isprintable():
        raise WaLinkError("bad_device", "a device JID has 1 to 255 characters")
    return value


async def _row(db: Any, *, lock: bool = False) -> Any:
    sql = _LOCK_DEVICE_SQL if lock else _DEVICE_SQL
    row = (await db.execute(text(sql), {"stale": PAIRING_STALE_S})).first()
    return row._mapping if row is not None else None


# ── The pairing ─────────────────────────────────────────────────────────────

async def start_pairing(db: Any, member_email: str) -> str:
    """Start a pairing for the member, or join the one of the member that runs.
    Gives ``pairing``.

    Raises :class:`WaLinkError` ``pairing_by_other`` while the pairing of
    another member runs. The error names no one. Raises ``exists`` while a
    device is connected: Disconnect comes first.
    """
    uid = await _member(db, member_email)
    row = await _row(db, lock=True)
    if row is None:
        if (await _execute(db, _INSERT_PAIRING_SQL, {"uid": uid})).first() is not None:
            return "pairing"
        # Another call made the row in between. Read it under the lock.
        row = await _row(db, lock=True)
    if row["state"] == "connected":
        raise WaLinkError("exists", "a device is connected")
    if row["state"] == "pairing" and row["started_by"] != uid and not row["stale"]:
        raise WaLinkError("pairing_by_other", "another admin connects the number now")
    if row["state"] == "pairing" and row["started_by"] == uid:
        # The admin starts again: the row gets a new time, so the grace and
        # the stale time count from this start.
        await _execute(db, _REFRESH_PAIRING_SQL, {"uid": uid})
        return "pairing"
    await _execute(db, _RESTART_PAIRING_SQL, {"uid": uid})
    return "pairing"


async def end_pairing(db: Any, member_email: str | None = None, *,
                      stale_only: bool = False, older_than_s: int = PAIRING_STALE_S) -> bool:
    """End the pairing of the member *member_email* that runs. With no member
    and *stale_only*, end a pairing of any member that is older than
    *older_than_s* seconds (:data:`PAIRING_STALE_S` when not given). True when
    a row changed.

    The page calls it after the service ended the pairing: a cancel, a start
    that the service refused, or a pairing whose time ran out (TC-WA-3)."""
    uid = await _member(db, member_email) if member_email is not None else None
    if uid is None and not stale_only:
        raise WaLinkError("not_member", "name the member, or end a stale pairing only")
    return (await _execute(db, _END_PAIRING_SQL, {
        "uid": uid, "stale": stale_only, "secs": int(older_than_s)})).first() is not None


async def apply_event(db: Any, device: str, event: str, name: str | None = None) -> bool:
    """Apply one event of the service to the device row of the bound org.
    True when a row changed.

    ``paired`` stores the JID on a row in ``pairing``. ``connected`` makes the
    row of an org with none, with the JID and the name, sets the state and the
    name of the row of that JID, or fixes a row that holds no live device. ``disconnected``, ``logged_out`` and
    ``banned`` set that state on the row of that JID at once.
    """
    if event not in EVENTS:
        raise WaLinkError("bad_event", "unknown event")
    jid = _device(device)
    label = None if name is None else clean_text(name, _MAX_NAME)
    await _row(db, lock=True)
    if event == "paired":
        return (await _execute(db, _PAIRED_SQL, {"device": jid})).first() is not None
    if event == "connected":
        made = (await _execute(db, _INSERT_CONNECTED_SQL, {
            "device": jid, "name": label or ""})).first()
        if made is not None:
            return True
    changed = (await _execute(db, _STATE_SQL, {
        "device": jid, "state": event,
        "name": label if event == "connected" else None})).first()
    if changed is None and event == "connected":
        changed = (await _execute(db, _FIX_CONNECTED_SQL, {
            "device": jid, "name": label})).first()
    return changed is not None


async def device_is(db: Any, device: str, *, lock: bool = False) -> bool:
    """True when *device* is the JID of the device row of the bound org. With
    *lock*, a Disconnect waits for the end of this transaction."""
    if not isinstance(device, str) or not device or len(device) > _MAX_DEVICE:
        return False
    sql = _DEVICE_IS_SQL + (" FOR SHARE" if lock else "")
    return (await db.execute(text(sql), {"device": device})).first() is not None


async def touch(db: Any, device: str) -> None:
    """Say that a message of *device* came in now."""
    await db.execute(text(_TOUCH_SQL), {"device": _device(device)})


async def set_disconnected(db: Any) -> bool:
    """Disconnect the device of the bound org: the state reads
    ``disconnected``, and the row forgets the JID. So no message of the old
    device comes in after it. The history stays. True when a row changed.

    The caller deletes the files that the number brought after the COMMIT of this one,
    in a new transaction (``files.drop_all``, §7.15.4)."""
    return (await _execute(db, _DISCONNECT_SQL, {})).first() is not None


async def status(db: Any, member_email: str | None = None) -> DeviceStatus:
    """The device of the bound org, for the page (TC-WA-3)."""
    row = await _row(db)
    if row is None:
        return DeviceStatus(state="none")
    uid = None
    if member_email:
        try:
            uid = await _member(db, member_email)
        except WaLinkError:
            uid = None
    pairing = row["state"] == "pairing" and not row["stale"]
    mine = pairing and uid is not None and row["started_by"] == uid
    gaps = (await db.execute(text(_OPEN_GAPS_SQL))).all()
    return DeviceStatus(
        state=row["state"], display_name=row["display_name"],
        last_message_at=row["last_message_at"], mine=mine,
        pairing_by_other=pairing and not mine,
        open_gaps=tuple(OpenGap(g.channel_id, g.reason, g.from_at, g.to_at) for g in gaps))


# ── The links ───────────────────────────────────────────────────────────────

async def linked_channel(db: Any, jid: str) -> str | None:
    """The active channel of the open link of the group *jid*, or None."""
    if not isinstance(jid, str) or not jid:
        return None
    row = (await db.execute(text(_LINKED_SQL + " AND l.group_jid = :jid"), {"jid": jid})).first()
    return str(row[0]) if row is not None else None


async def open_link(db: Any, jid: str, *, lock: bool = False) -> tuple[str, str] | None:
    """The active channel and the id of the open link of the group *jid*, or
    None. With *lock*, an unlink waits for the end of this transaction. The
    caller then holds the lock of the channel already (``ingest.lock_open``)."""
    if not isinstance(jid, str) or not jid:
        return None
    sql = _OPEN_LINK_SQL + (" FOR SHARE OF l" if lock else "")
    row = (await db.execute(text(sql), {"jid": jid})).first()
    return (str(row[0]), str(row[1])) if row is not None else None


async def linked_groups(db: Any) -> dict[str, tuple[str, str]]:
    """The channel and its title of each open link of the bound org whose channel is
    active, by the JID of its group, for the list of groups of the page (TC-WA-3)."""
    sql = _LINKED_SQL.replace(
        "SELECT l.channel_id::text", "SELECT l.group_jid, l.channel_id::text, c.title", 1)
    return {str(r[0]): (str(r[1]), str(r[2] or ""))
            for r in (await db.execute(text(sql))).all()}


async def kept_groups(db: Any) -> dict[str, str]:
    """The active channel of each group of the live device that has no open
    link, by its JID. An unlink keeps the channel, its readers and its period
    (§7.12.6), and a link again uses that channel. So a door that asks for the
    consent of an admin can name the people who read it already (TC-WA-3b)."""
    rows = (await db.execute(text(_KEPT_SQL))).all()
    return {str(r[0]): str(r[1]) for r in rows}


async def linked_channels(db: Any) -> list[str]:
    """The active channel of each open link of the bound org."""
    return [str(r[0]) for r in (await db.execute(text(_LINKED_SQL))).all()]


async def link_group(
    db: Any,
    member_email: str,
    jid: str,
    title: str,
    readers: Iterable[str],
    keep_days: int | None = store.DEFAULT_KEEP_DAYS,
    notice_confirmed: bool = False,
    join_channel_id: Any = None,
) -> Linked:
    """Link the group *jid* of the device to a team chat, in the caller's
    transaction.

    With *join_channel_id*, the group from a file takes the live id of the
    group (``store.bind_provider``). Else the channel of the group is new, or
    the active one of an earlier link (``store.link_whatsapp_group``).

    Raises :class:`WaLinkError` ``no_notice`` when the admin did not confirm
    the notice, ``linked`` while the group has an open link, ``no_channel``
    for a *join_channel_id* that is not a group from a file, and
    :class:`store.ReaderError` with no reader. Each check comes before the
    first write.
    """
    if notice_confirmed is not True:
        raise WaLinkError("no_notice", "confirm the notice to the group first")
    group = store.group_jid(jid)
    uid = await _member(db, member_email)
    if await linked_channel(db, group) is not None:
        raise WaLinkError("linked", "the group is linked already")
    names = list(readers or ())
    if join_channel_id is not None:
        channel = await store.bind_provider(
            db, join_channel_id, jid=group, readers=names, changed_by=member_email)
        if channel is None:
            raise WaLinkError("no_channel", "no group from a file has that id")
        created, joined = False, True
    else:
        channel, created = await store.link_whatsapp_group(
            db, jid=group, title=title, created_by=member_email, readers=names,
            keep_days=keep_days)
        joined = False
    row = (await _execute(db, _INSERT_LINK_SQL, {
        "cid": channel.id, "jid": group, "uid": uid})).first()
    if row is None:
        raise WaLinkError("linked", "the group is linked already")
    return Linked(channel_id=channel.id, link_id=str(row[0]), created=created,
                  joined=joined, readers=len(names))


async def is_linked(db: Any, channel: TeamChannel) -> bool | None:
    """True for a WhatsApp group with an open link. None for a group of Team chats
    with no open link: a link that ended, or a file that a person imported. Such a
    channel has no way out. False for each other channel."""
    if channel.kind != "whatsapp_group":
        return False
    if (await db.execute(text(_IS_LINKED_SQL), {"cid": channel.id})).first() is not None:
        return True
    ours = str(channel.provider_id or "").startswith((store.WAL_PREFIX, store.IMPORT_PREFIX))
    return None if ours else False


async def device_phone(db: Any) -> str | None:
    """The digits of the number of the org, from the JID of its device."""
    row = await _row(db)
    raw = str((row["device_jid"] if row is not None else "") or "")
    user, _, server = raw.partition("@")
    digits = user.partition(":")[0]
    return digits if server == "s.whatsapp.net" and digits.isdigit() else None


async def set_answers_paused(db: Any, *, paused: bool) -> bool:
    """Pause the answers of Mira in each group of the org, or end the pause
    (FO-71b). True when that changed something. An org with no number has no row
    to change."""
    return (await db.execute(text(_PAUSE_ANSWERS_SQL), {"paused": paused})).first() is not None


async def people_ask(db: Any, channel_id: Any) -> tuple[str, Any] | None:
    """The group JID of the open link of the channel, and the time of the
    database now. None when the channel has no open link in the bound org."""
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    row = (await db.execute(text(_PEOPLE_ASK_SQL), {"cid": cid})).first()
    return None if row is None else (row._mapping["group_jid"], row._mapping["at"])


async def people_heard(db: Any, channel_id: str, asked_at: Any, *, whole: bool) -> bool:
    """Keep if the list of the people that the gateway asked for at *asked_at*
    was whole. False when a later ask has its answer already, or when the link
    is over: the caller then keeps nothing of the list."""
    return (await db.execute(text(_PEOPLE_HEARD_SQL), {
        "cid": channel_id, "at": asked_at, "whole": whole})).first() is not None


async def unlink_group(db: Any, jid: str) -> bool:
    """End the open link of the group *jid*. The channel and its history stay,
    and each photo and file that the number brought goes (§7.15.4). True when a
    link ended."""
    group = store.group_jid(jid)
    link = await open_link(db, group)
    if link is not None:
        await files.lock_channel(db, link[0])
    row = (await _execute(db, _UNLINK_SQL, {"jid": group})).first()
    if row is None:
        return False
    await files.drop_channel(db, str(row[0]))
    return True


def record_link(actor: str, linked: Linked, keep_days: int | None) -> None:
    """The audit row of a link, AFTER the commit. It holds the ids and the
    counts, and never the JID or the title."""
    from gateway.routes.admin._common import record_admin_change

    record_admin_change(
        actor, "org.team_chat_linked", f"team_chat:{linked.channel_id}",
        link_id=linked.link_id, created=linked.created, joined=linked.joined,
        readers=linked.readers, keep_days=keep_days)


async def forget_member(db: Any, user_id: Any) -> int:
    """Take the member *user_id* off the device row and off each link of the
    bound org, for the purge of a member. The device and the links stay.
    Returns the count of rows."""
    uid = _channel_uuid(user_id)
    if uid is None:
        return 0
    done = 0
    # The link comes before the device, as in each writer of the two.
    for sql in (_FORGET_LINKS_SQL, _FORGET_DEVICE_SQL):
        done += int((await db.execute(text(sql), {"uid": uid})).rowcount or 0)
    return done


# ── The messages to the own team (WN-10, §7.12.8) ───────────────────────────

#: The switch names the device of now, so another number starts with it off.
_SWITCH_SQL = """
UPDATE team_chat_wa_devices
   SET team_send_jid = CASE WHEN CAST(:on AS boolean) THEN device_jid END
 WHERE organization_id = CAST(:org AS uuid)
   AND (NOT CAST(:on AS boolean) OR (state = 'connected' AND device_jid IS NOT NULL))
RETURNING COALESCE(team_send_jid = device_jid, false) AS team
"""


async def set_team(db: Any, org: str, *, on: bool) -> bool | None:
    """Turn "Send to the team" on or off for the device of now. None when the
    org has no connected device to turn it on for."""
    row = (await db.execute(text(_SWITCH_SQL), {"org": org, "on": on})).first()
    if row is None:
        return None if on else False
    return bool(row[0])
