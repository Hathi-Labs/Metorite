"""The sweep of the old messages of the team chats (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §7.2 item 8 and D-TCH-6. An admin
picks how long the org keeps the messages of a group
(``team_channels.keep_days``). Each hour this sweep deletes the messages that
are older. NULL means "until I remove the group", so it deletes nothing there.

Rules that must stay true:

* **It reads no flag.** A group keeps its promise when ``TEAM_CHATS_ORGS``
  loses the org.
* It binds one org at a time (R5). The list of the orgs comes from
  ``org_events._organization_ids``, so this module adds no unbound read.
* It deletes in small batches, each one in its own short transaction. A delete
  reads the period of the group again, so an admin who makes the period
  longer stops it at once.
* A log line holds counts and ids only.

The gateway lifespan (``main.py``) starts it and stops it.
Fence: ``tests/unit/test_team_chats_routes_r8.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from acb_common import get_logger
from acb_common.db import mark_background, tenant_session
from sqlalchemy import text

from gateway.team_channels.store import _BOUND_ORG

_log = get_logger("gateway.team_channels.sweep")

#: The time between two sweeps, in seconds.
SWEEP_EVERY_S = 3600
#: The most rows that one transaction deletes.
BATCH = 1000
#: The most batches of one group in one pass. The next pass goes on.
MAX_BATCHES = 200

_PERIODS_SQL = f"""
SELECT id::text AS id, keep_days
  FROM team_channels
 WHERE organization_id = {_BOUND_ORG}
   AND keep_days IS NOT NULL
 ORDER BY id
"""

#: The oldest rows first, through ``idx_team_channel_messages_newest``. The
#: cutoff is the one of ``ingest``, so no import brings a row back.
_DELETE_SQL = f"""
DELETE FROM team_channel_messages
 WHERE organization_id = {_BOUND_ORG}
   AND id IN (
       SELECT m.id
         FROM team_channel_messages m
        WHERE m.organization_id = {_BOUND_ORG}
          AND m.channel_id = CAST(:cid AS uuid)
          AND m.sent_at < now() - make_interval(hours => 24 * CAST(:days AS integer))
          AND EXISTS (
              SELECT 1 FROM team_channels c
               WHERE c.organization_id = {_BOUND_ORG}
                 AND c.id = CAST(:cid AS uuid)
                 AND c.keep_days = CAST(:days AS integer))
        ORDER BY m.sent_at
        LIMIT CAST(:n AS integer))
"""


async def _delete_batch(organization_id: str, channel_id: str, days: int) -> int:
    async with tenant_session(organization_id) as db:
        result = await db.execute(
            text(_DELETE_SQL), {"cid": channel_id, "days": days, "n": BATCH})
    return int(result.rowcount or 0)


async def sweep_org(organization_id: str) -> int:
    """Delete the old messages of ONE org. Returns the count."""
    async with tenant_session(organization_id) as db:
        periods = [(m["id"], int(m["keep_days"])) for m in (
            row._mapping for row in (await db.execute(text(_PERIODS_SQL))).all())]
    deleted = 0
    for channel_id, days in periods:
        for _ in range(MAX_BATCHES):
            n = await _delete_batch(organization_id, channel_id, days)
            deleted += n
            if n < BATCH:
                break
            await asyncio.sleep(0)
    return deleted


async def sweep_once() -> int:
    """One pass over every org. One bad org does not stop the others."""
    # Inside the function: the package of the WhatsApp routes is heavy.
    from gateway.routes.whatsapp.org_events import _organization_ids

    deleted = 0
    for org in await _organization_ids():
        try:
            deleted += await sweep_org(org)
        except Exception as exc:
            _log.warning("team_chats.sweep_org_failed", organization_id=org,
                         error_type=type(exc).__name__)
    if deleted:
        _log.info("team_chats.swept", rows=deleted)
    return deleted


async def _sweep_loop() -> None:
    mark_background()
    while True:
        try:
            await sweep_once()
        except Exception as exc:  # one bad pass never ends the loop
            _log.warning("team_chats.sweep_failed", error_type=type(exc).__name__)
        await asyncio.sleep(SWEEP_EVERY_S)


_task: asyncio.Task[Any] | None = None


async def start_sweep() -> None:
    """Start the one loop (the gateway lifespan)."""
    global _task
    if _task and not _task.done():
        return
    _task = asyncio.create_task(_sweep_loop())
    _log.info("team_chats.sweep_started")


async def stop_sweep() -> None:
    """Cancel the loop and wait for it to end (gateway shutdown)."""
    global _task
    task, _task = _task, None
    if task and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
