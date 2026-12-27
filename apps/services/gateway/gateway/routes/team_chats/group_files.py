"""The photos and the files of a linked WhatsApp group (FILES-1a, task 6748).

Spec: ``project-docs/specs/team_chats.md`` §7.15. The door (``wa_door.py``)
calls :func:`asked` and :func:`take`. The hourly loop (``sweep.py``) calls
:func:`sweep_objects`, and the purge door of an org calls :func:`purge_objects`.
The module is not in ``team_channels``, because it opens its own sessions, and
that package opens none (R5).

**The order of** :func:`take`. No session of the database is open while the
bytes go to the object store.

1. A session: the flag, the device, the open link, a media message with no
   file, and the bytes that the org holds.
2. The cap of the day, :data:`FILES_A_DAY` for each org.
3. The type of the bytes, in a thread.
4. The object, when the object store is on.
5. A session: the lock of the group. Then the flag, the link and the device
   once more, under a shared lock. Then the row.

When a person deleted the message, unlinked the group or removed the number
during step 4, step 5 writes no row, and the object goes at once. When that
delete fails, the sweep finds the object later, as an orphan.

**No log line holds a name, an id of a message, a group, a device or a key.**
Each line holds a fixed code and counts.

Fence: ``tests/unit/test_team_chats_files_r8.py``.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
from collections.abc import Awaitable, Callable, Iterable
from datetime import timedelta
from typing import Any

from acb_common import get_logger, object_store
from gateway.db import tenant_session
from gateway.jobs import daily_cap
from gateway.team_channels import files, ingest, wa_link
from gateway.team_channels.flags import team_chats_files_allowed
from gateway.team_channels.store import TeamChannelError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

_log = get_logger("gateway.team_chats.files")

SOURCE = "trial"
#: The files of one org in one UTC day (§7.15.3 item 7).
FILES_A_DAY = 300
CAP = "team_chats.files"
#: The SQLSTATE of a lock that did not come in its time.
_NO_LOCK = "55P03"

#: An object that no row names is an orphan after this time. :func:`take` puts
#: the object first and writes its row a moment later.
ORPHAN_AGE = timedelta(hours=1)
#: More orphans than this are never deleted: the database may have lost rows.
MAX_ORPHANS = 20
#: The most the clock of the database and the clock of this host may differ.
MAX_CLOCK_SKEW = timedelta(minutes=5)
#: The keys of removed files that one pass deletes, and one read of the rows.
DROPS_A_PASS = 5000
#: The most seconds that the purge of an org waits for its objects, and the
#: failed deletes after which it stops.
PURGE_WAIT_S = 60.0
MAX_PURGE_FAILURES = 5
KEYS_A_READ = 1000


async def asked(db: Any, org: str, channel_id: str,
                sent: Iterable[tuple[str, str, str | None]]) -> list[str]:
    """The ids of *sent* whose file the gateway wants, in their order. Empty
    off the flag and past the cap of the day.

    One of *sent* is the id of a message, the id of its sender and the phone of
    its sender. The rule of ``voice.asked`` holds: the client of a sender
    chooses the id. So the gateway asks only when the row is of the same
    sender, and an id that two persons of one batch use is asked for by neither.

    It asks also when the org is full. The door then writes ``org_full``, so
    the page can say why there is no file.
    """
    sent = list(sent)
    if not sent or not team_chats_files_allowed(org):
        return []
    rows = await files.wanted(db, channel_id, SOURCE, [key for key, _, _ in sent])
    for key, sender_id, phone in sent:
        row = rows.get(key)
        if row is not None and not ((sender_id and row.sender_id == sender_id)
                                    or (phone and row.sender_address == phone)):
            rows.pop(key)
    if not rows:
        return []
    try:
        if await daily_cap.used(CAP, org, daily_cap.utc_date()) >= FILES_A_DAY:
            return []
    except Exception as exc:  # no count, no file: `take` would refuse it too
        _log.warning("team_chats.files_cap_unavailable", error=type(exc).__name__)
        return []
    return list(dict.fromkeys(key for key, _, _ in sent if key in rows))


async def _link(db: Any, org: str, body: dict[str, Any], *, lock: bool = False
                ) -> tuple[str, str] | None:
    """The channel and the open link of the file, while the flag and the device
    hold. The link comes before the device, as in each writer of the two
    (``wa_link.forget_member``)."""
    if not team_chats_files_allowed(org):
        return None
    link = await wa_link.open_link(db, body["group_id"], lock=lock)
    if link is None or not await wa_link.device_is(db, body["device"], lock=lock):
        return None
    return link


async def _record(org: str, body: dict[str, Any], link: tuple[str, str], want: files.Wanted,
                  state: str, new: files.NewFile | None = None, key: str | None = None,
                  content: bytes | None = None) -> bool:
    """Step 5. True when the row is written. The channel comes first, as in
    ``store.archive_channel``, so the two never wait for each other."""
    async with tenant_session(org) as db:
        try:
            await ingest.lock_open(db, link[0])
        except TeamChannelError as exc:
            if exc.code != "no_channel":
                raise
            return False  # an admin removed the group
        if await _link(db, org, body, lock=True) != link:
            return False
        return await files.put(db, link[0], want.message_id, state, name=want.media_name,
                               new=new, object_key=key, content=content)


def _opened(raw: str, name: str | None) -> tuple[bytes, files.NewFile] | None:
    """The bytes of one body and their facts, or None for bytes that are no
    file. It runs in a thread."""
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None
    if not data or len(data) > files.MAX_BYTES:
        return None
    return data, files.facts(data, name)


async def _delete(org: str, key: str) -> bool:
    try:
        await object_store.delete(key, organization_id=org)
    except Exception as exc:  # the type only, and the sweep tries it again
        _log.warning("team_chats.files_delete_failed", organization_id=org,
                     error=type(exc).__name__)
        return False
    return True


async def _give_to_sweep(org: str, key: str) -> None:
    try:
        async with tenant_session(org) as db:
            await files.drop_key(db, key)
    except (SQLAlchemyError, TeamChannelError, OSError) as exc:  # then it is an orphan
        _log.warning("team_chats.files_drop_failed", organization_id=org,
                     error=type(exc).__name__)


async def keep(org: str, data: bytes, new: files.NewFile,
               record: Callable[[str | None, bytes | None], Awaitable[bool]]) -> bool:
    """Put the bytes in their one home, and then write the row with *record*.
    True when the row is there. The live number and an export share this step.

    *record* gets the key of the object, or the bytes on a box with no store. An
    object whose row did not come goes at once. A statement that failed also
    has no row: the store gives it as a ``TeamChannelError``, and a lock that did
    not come in its time is one too. Each other fault of the database leaves the
    object to the sweep: the commit may have worked, and then a row names it.

    A put that failed may have left its object. The sweep gets its key, and
    does not count it as an orphan.
    """
    if not object_store.enabled():
        return await record(None, data)
    key = object_store.new_key(files.SLUG, organization_id=org)
    try:
        await object_store.put_bytes(files.SLUG, data, content_type=new.mime, key=key,
                                     organization_id=org, max_bytes=files.MAX_BYTES)
    except object_store.ObjectStoreError:
        await _give_to_sweep(org, key)
        raise
    try:
        kept = await record(key, None)
    except TeamChannelError:
        await _delete(org, key)
        raise
    except SQLAlchemyError as exc:
        if getattr(getattr(exc, "orig", None), "sqlstate", None) == _NO_LOCK:
            await _delete(org, key)
        raise
    if not kept:
        await _delete(org, key)
    return kept


async def take(org: str, body: dict[str, Any]) -> tuple[str, dict[str, int]]:
    """Take one body of the door. Gives a fixed code and counts for its log
    line. A fault of the database goes to the caller."""
    raw = body.pop("data", None)
    in_store = object_store.enabled()
    async with tenant_session(org) as db:
        link = await _link(db, org, body)
        if link is None:
            return "not_linked", {}
        want = (await files.wanted(db, link[0], SOURCE, [body["id"]])).get(body["id"])
        if want is None:
            return "not_wanted", {}
        used = await files.used_bytes(db)

    async def end(state: str) -> tuple[str, dict[str, int]]:
        kept = await _record(org, body, link, want, state)
        return f"file_{state}" if kept else "file_gone", {}

    if raw is None:
        return await end("too_large")
    cap = files.ORG_BYTES_STORE if in_store else files.ORG_BYTES_POSTGRES
    # Base64 holds three bytes in four characters.
    if used + len(raw) * 3 // 4 > cap:
        return await end("org_full")
    try:
        if not await daily_cap.reserve(CAP, org, daily_cap.utc_date(), FILES_A_DAY):
            return "daily_cap", {}
    except Exception as exc:  # no count, no file
        _log.warning("team_chats.files_cap_unavailable", error=type(exc).__name__)
        return "cap_unavailable", {}

    opened = await asyncio.to_thread(_opened, raw, want.media_name)
    del raw
    if opened is None:
        return await end("failed")
    data, new = opened

    async def record(key: str | None, content: bytes | None) -> bool:
        return await _record(org, body, link, want, "stored", new, key, content)

    try:
        kept = await keep(org, data, new, record)
    except object_store.ObjectStoreError as exc:
        _log.warning("team_chats.files_put_failed", error=type(exc).__name__)
        return await end("failed")
    return "file_stored" if kept else "file_gone", {"bytes": new.size if kept else 0}


# ── The objects that must go ────────────────────────────────────────────────

async def _sweep_drops(org: str) -> int:
    """Delete the object of each row that went. No wait and no brake: a person
    asked for each one, and the trigger of migration 860 kept its key."""
    async with tenant_session(org) as db:
        keys = await files.drops(db, DROPS_A_PASS)
    gone: list[str] = []
    for key in keys:
        if not await _delete(org, key):
            break  # the store does not answer, and the next pass goes on
        gone.append(key)
    if gone:
        async with tenant_session(org) as db:
            await files.forget_drops(db, gone)
    return len(gone)


async def sweep_objects(org: str) -> int:
    """Delete the objects of one org that no row names. Returns the count. With
    the object store off it does nothing, and the drops wait.

    An object with no row and no drop is an orphan: the process ended between
    the put and the row. It waits :data:`ORPHAN_AGE`. More than
    :data:`MAX_ORPHANS` of them stay, and so does each one of an org with no
    file in the store. One error line says so. A database that lost its rows, or
    a reduced copy that names the live bucket, looks the same. It reads no flag, so an org that left the
    list loses its removed files too.
    """
    if not object_store.enabled():
        return 0
    deleted = await _sweep_drops(org)
    async with tenant_session(org) as db:
        now = (await db.execute(text("SELECT clock_timestamp()"))).scalar_one()
    listed = await object_store.list_keys(files.SLUG, organization_id=org)
    if any(k.modified > now + MAX_CLOCK_SKEW for k in listed):
        _log.error("team_chats.files_clock_skew", organization_id=org)
        return deleted
    old = [k.key for k in listed if k.modified < now - ORPHAN_AGE]
    orphans: list[str] = []
    for at in range(0, len(old), KEYS_A_READ):
        batch = old[at:at + KEYS_A_READ]
        async with tenant_session(org) as db:
            held = await files.named(db, batch)
        orphans += [k for k in batch if k not in held]
    if not orphans:
        return deleted
    async with tenant_session(org) as db:
        some_row = await files.holds_objects(db)
    if len(orphans) > MAX_ORPHANS or not some_row:
        _log.error("team_chats.files_orphans_kept", organization_id=org, orphans=len(orphans),
                   listed=len(listed), some_row=some_row)
        return deleted
    for key in orphans:
        deleted += int(await _delete(org, key))
    return deleted


async def purge_objects(org: str) -> dict[str, Any]:
    """Delete each object of an org that is gone, after the commit of its purge.
    Gives ``{"deleted": n, "complete": bool}`` for the receipt.

    It never raises, and it ends after :data:`PURGE_WAIT_S`. When objects may
    stay, it writes one error line with the org id, because no later sweep visits
    this org. ``docs/team_chats_runbook.md`` says what to do then.
    """
    done: dict[str, Any] = {"deleted": 0, "complete": True}
    if not object_store.enabled():
        return done

    async def run() -> None:
        failed = 0
        for listed in await object_store.list_keys(files.SLUG, organization_id=org):
            if await _delete(org, listed.key):
                done["deleted"] += 1
                continue
            failed += 1
            done["complete"] = False
            if failed >= MAX_PURGE_FAILURES:
                return

    error = "delete"
    try:
        await asyncio.wait_for(run(), PURGE_WAIT_S)
    except Exception as exc:  # the type only
        done["complete"], error = False, type(exc).__name__
    if not done["complete"]:
        _log.error("team_chats.files_purge_incomplete", organization_id=org,
                   deleted=done["deleted"], error=error)
    return done
