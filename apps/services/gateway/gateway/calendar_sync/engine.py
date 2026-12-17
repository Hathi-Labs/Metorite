"""One sync of one calendar connection (WS-CAL CE-10).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1 item 4.

The steps, and why they are shaped so:

1. **Read** (short session): the row, and its flag. A flag-off org, a member
   off ``CALENDAR_SYNC_MEMBERS``, a ``disconnected`` or ``needs_reconnect``
   row ends here. NO request leaves.
2. **The token** (``connections.fresh_credential``, its own session).
3. **The provider call, with no session open.** A cursor of Google or Graph
   that is dead (``CursorExpired``) gets ONE full list. A connection whose
   last full list is older than a day gets a full list too (it also prunes
   the rows outside the window, spec audit G3).
4. **Write** (one transaction): the row is locked ``FOR NO KEY UPDATE`` (the
   same lock as the disconnect). If the row is no longer ``connected``, or the
   cursor moved while the call ran (another worker), the result is dropped.
   Else the writer runs, the cursor is saved and ``last_sync_at`` is set.

An error sets ``last_error`` to a short word. ``NeedsReconnect`` is marked by
``shared_token`` and is never retried.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_logger
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway.calendar_sync import connections, flags
from gateway.calendar_sync.provider import (
    CalendarProvider,
    CursorExpired,
    NeedsReconnect,
    ProviderError,
    RateLimited,
    SourceError,
    Window,
)
from gateway.calendar_sync.writer import (
    DROP_CALENDARS_SQL,
    MOVE_SQL,
    WriteStats,
    apply_changes,
)
from gateway.connections import store

_log = get_logger("calendar_sync.engine")

#: A full list at least this often.
FULL_EVERY = timedelta(hours=24)

#: Connections in a sync in THIS worker. Another worker is caught by the cursor
#: check of step 4.
_running: set[str] = set()


@dataclass(frozen=True)
class SyncOutcome:
    status: str  # ok | skipped | busy | needs_reconnect | error
    added: int = 0
    updated: int = 0
    removed: int = 0
    code: str | None = None


ERROR_BACKOFF = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(UTC)


async def sync_connection(
    org: str, connection_id: str, provider: CalendarProvider,
    *, force_full: bool = False,
) -> SyncOutcome:
    """Sync one connection. Never raises for a provider failure."""
    if connection_id in _running:
        return SyncOutcome("busy")
    _running.add(connection_id)
    try:
        return await _sync(org, connection_id, provider, force_full)
    finally:
        _running.discard(connection_id)


@dataclass(frozen=True)
class _Plan:
    """What one sync reads (CE-10e). Built with no session open."""

    calendars: list[dict[str, Any]]  # the readable calendars, primary first
    listed: bool  # True when this sync listed them (they are saved)
    read: list[str]  # the ticked ids: their rows stay
    reads: list[tuple[str, bool, Any]]  # (calendar id, primary, SyncResult)
    skipped: list[str]  # ticked ids whose read failed with 403 or 404


async def _sync(
    org: str, connection_id: str, provider: CalendarProvider, force_full: bool,
) -> SyncOutcome:
    if not flags.read_allowed(org):
        return SyncOutcome("skipped", code="flag_off")
    async with tenant_session(org) as db:
        conn = await connections.get_connection(db, org, connection_id)
    if conn is None or conn.provider != provider.provider:
        return SyncOutcome("skipped", code="not_found")
    if not flags.read_allowed(org, conn.member_email):
        return SyncOutcome("skipped", code="flag_off")
    if conn.status == store.STATUS_NEEDS_RECONNECT:
        return SyncOutcome("needs_reconnect", code=conn.last_error)
    if conn.status != store.STATUS_CONNECTED:
        return SyncOutcome("skipped", code=conn.status)
    start = conn.provider_meta.get(connections.META_CURSORS)
    last_full = connections.full_sync_at(conn)
    now = _now()
    full = force_full or last_full is None or now - last_full >= FULL_EVERY
    try:
        cred = await connections.fresh_credential(org, conn, provider)
        if cred is None:
            return SyncOutcome("skipped", code="no_credential")
        plan = await _read(conn, provider, cred, Window.around(now), full)
    except NeedsReconnect as exc:
        code = store.safe_error_code(exc.code or "unauthorized")
        await _mark_reconnect(org, connection_id, code)
        return SyncOutcome("needs_reconnect", code=code)
    except (RateLimited, ProviderError, SourceError) as exc:
        code = store.safe_error_code(getattr(exc, "code", None) or "provider_error")
        await _record_error(org, connection_id, code)
        _log.warning("calendar_sync.failed", organization_id=org, code=code)
        return SyncOutcome("error", code=code)
    except asyncio.CancelledError:
        raise
    try:
        outcome = await _write(org, connection_id, provider, conn, plan,
                               start, full, now)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # a write failure is an outcome, not a 500
        _log.warning("calendar_sync.write_failed", organization_id=org,
                     error=type(exc).__name__)
        await _record_error(org, connection_id, "write_failed")
        return SyncOutcome("error", code="write_failed")
    if outcome.status == "ok":
        _log.info("calendar_sync.ok", organization_id=org, added=outcome.added,
                  updated=outcome.updated, removed=outcome.removed, full=full,
                  calendars=len(plan.reads))
    return outcome


async def _read(
    conn: store.Connection, provider: CalendarProvider, cred: Any,
    window: Window, full: bool,
) -> _Plan:
    """List the calendars when due, then read each ticked one (CE-10e).

    No session is open here. Each calendar keeps its own cursor, so a 410 on
    one calendar reads that calendar again in full, and the other cursors
    stay. While the primary calendar has no cursor (the first sync), only the
    primary calendar is read, so its events show at once. The next tick reads
    the rest.
    """
    cals = None if full else connections.stored_calendars(conn)
    listed = cals is None
    if cals is None:
        cals = connections.readable_calendars(
            await provider.list_calendars(cred), connections.metorite_calendar_id(conn))
    if not cals:
        # An empty list would delete every row of the connection. Fail instead.
        raise ProviderError("no_calendar")
    off = connections.calendars_off(conn)
    ticked = [c for c in cals if c["id"] not in off]
    have = {} if full else connections.cursors(conn)
    primary = next((c for c in ticked if c["primary"]), None)
    todo = ticked
    first = connections.full_sync_at(conn) is None and not connections.cursors(conn)
    if primary is not None and first:
        todo = [primary]  # the first sync ever: the primary calendar shows at once
    reads: list[tuple[str, bool, Any]] = []
    skipped: list[str] = []
    for cal in todo:
        cal_id, is_primary = cal["id"], cal["primary"]
        # The primary calendar keeps the provider's own default path, as
        # before CE-10e ("primary" at Google, the default calendar at Graph).
        target = None if is_primary else cal_id
        try:
            try:
                result = await provider.sync(cred, have.get(cal_id), window,
                                             calendar_id=target)
            except CursorExpired:
                result = await provider.sync(cred, None, window, calendar_id=target)
        except ProviderError as exc:
            # A calendar that was deleted or unshared since the list. The
            # primary calendar never skips: its failure fails the sync.
            if is_primary or exc.code not in ("not_found", "forbidden"):
                raise
            skipped.append(cal_id)
            continue
        reads.append((cal_id, is_primary, result))
    return _Plan(calendars=cals, listed=listed, read=[c["id"] for c in ticked],
                 reads=reads, skipped=skipped)


async def _write(
    org: str, connection_id: str, provider: CalendarProvider,
    conn: store.Connection, plan: _Plan, start_cursors: Any,
    full: bool, now: datetime,
) -> SyncOutcome:
    async with tenant_session(org) as db:
        locked = await store.lock_by_id(db, org, connection_id)
        if locked is None or locked.status != store.STATUS_CONNECTED:
            return SyncOutcome("skipped", code="disconnected")
        if locked.provider_meta.get(connections.META_CURSORS) != start_cursors:
            return SyncOutcome("busy")  # another worker wrote first
        if (locked.provider_meta.get(connections.META_ACCOUNT_ID)
                != conn.provider_meta.get(connections.META_ACCOUNT_ID)):
            return SyncOutcome("busy")  # the member connected another account
        # The member may have unticked a calendar while the call ran: the
        # choice at the lock wins.
        off = connections.calendars_off(locked)
        read = [c for c in plan.read if c not in off]
        primary_ids = {c["id"] for c in plan.calendars if c["primary"]}
        added = updated = removed = 0
        new_cursors = {k: v for k, v in connections.cursors(locked).items()
                       if k in read} if not full else {}
        reads = [r for r in plan.reads if r[0] not in off]
        # An event that one calendar reports gone and another reports live has
        # MOVED (Google keeps the id across "Move to"). Its delete is dropped,
        # and the live calendar takes the row over below.
        live: dict[str, tuple[str, bool]] = {}
        for cal_id, is_primary, result in reads:
            for ev in result.changes:
                if not ev.deleted:
                    live.setdefault(ev.external_id, (cal_id, is_primary))
        moved: dict[str, tuple[str, bool]] = {}
        for cal_id, is_primary, result in reads:
            keep = []
            for ev in result.changes:
                if ev.deleted and ev.external_id in live and live[ev.external_id][0] != cal_id:
                    moved[ev.external_id] = live[ev.external_id]
                    continue
                keep.append(ev)
            stats: WriteStats = await apply_changes(
                db, org, locked, provider.source, replace(result, changes=keep),
                calendar_id=cal_id, primary=is_primary,
                window=Window.around(now), read_at=now)
            added, updated, removed = (added + stats.added, updated + stats.updated,
                                       removed + stats.removed)
            if result.next_cursor:
                new_cursors[cal_id] = result.next_cursor
            else:
                new_cursors.pop(cal_id, None)
        for ext_id, (cal_id, is_primary) in moved.items():
            await db.execute(text(MOVE_SQL), {
                "org": org, "conn": connection_id, "external_id": ext_id,
                "cal": cal_id, "primary": is_primary})
        dropped = (await db.execute(text(DROP_CALENDARS_SQL), {
            "org": org, "conn": connection_id, "read": read,
            "primary_read": bool(primary_ids & set(read)),
        })).rowcount or 0
        removed += dropped
        if dropped:
            # One Google event in two calendars is one row, kept by the first
            # calendar. When that calendar goes, the other calendar must list
            # the event again, so every calendar reads in full once.
            new_cursors = {}
        meta: dict[str, Any] = {
            connections.META_CURSORS: connections.dump_cursors(new_cursors),
            connections.META_RETRY_AT: ""}
        if plan.listed:
            # A calendar that failed with 403 or 404 stays on the list, so the
            # member can still untick it. The next full read lists again.
            meta[connections.META_CALENDARS] = json.dumps(plan.calendars)
        if full:
            meta[connections.META_FULL_AT] = now.isoformat()
        await store.merge_provider_meta(db, org, connection_id, meta)
        await store.set_status(db, org, connection_id, store.STATUS_CONNECTED, None)
        await store.mark_synced(db, org, connection_id)
    return SyncOutcome("ok", added, updated, removed)


async def _record_error(org: str, connection_id: str, code: str) -> None:
    try:
        async with tenant_session(org) as db:
            # Lock first: a disconnect in flight must finish before the status
            # is read, or this write would revive a disconnected row.
            row = await store.lock_by_id(db, org, connection_id)
            if row is not None and row.status == store.STATUS_CONNECTED:
                await store.set_status(db, org, connection_id, store.STATUS_CONNECTED, code)
                await store.merge_provider_meta(db, org, connection_id, {
                    connections.META_RETRY_AT:
                        (_now() + ERROR_BACKOFF).isoformat()})
    except Exception as exc:  # the record never hides the sync error
        _log.warning("calendar_sync.error_record_failed", error=type(exc).__name__)


async def mark_reconnect(org: str, connection_id: str, code: str) -> None:
    """The same mark, for a call outside the sync (CE-19)."""
    await _mark_reconnect(org, connection_id, code)


async def _mark_reconnect(org: str, connection_id: str, code: str) -> None:
    """Mark the row (``shared_token`` already did for a dead refresh token; an
    API 401 with a fresh token comes here)."""
    try:
        async with tenant_session(org) as db:
            await store.mark_needs_reconnect(db, org, connection_id, code)
    except Exception as exc:
        _log.warning("calendar_sync.reconnect_mark_failed", error=type(exc).__name__)
