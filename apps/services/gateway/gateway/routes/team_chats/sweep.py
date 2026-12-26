"""The sweep of the old messages of the team chats (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §7.2 item 8 and D-TCH-6. An admin
picks how long the org keeps the messages of a group
(``team_channels.keep_days``). Each hour this sweep deletes the messages that
are older. It also deletes the old rows of the answers of Mira, which hold no
text (FO-71b). NULL means "until I remove the group", so it deletes nothing there.

Rules that must stay true:

* **It reads no flag.** A group keeps its promise when ``TEAM_CHATS_ORGS``
  loses the org.
* It binds one org at a time (R5). The list of the orgs comes from
  ``org_events._organization_ids``, so this module adds no unbound read.
* It deletes in small batches, each one in its own short transaction. A delete
  reads the period of the group again, so an admin who makes the period
  longer stops it at once. The SQL is in ``team_channels/chat_admin.py``. The
  package opens no session, so the loop is here.
* The same pass then deletes the objects of the files that went (FILES-1a,
  §7.15.4). ``group_files.sweep_objects`` holds the rules. It runs after the
  messages of every org, so a store that fails or hangs stops no delete there.
* A log line holds counts and ids only.

The gateway lifespan (``main.py``) starts it and stops it.
Fence: ``tests/unit/test_team_chats_routes_r8.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from acb_common import get_logger
from acb_common.db import mark_background
from gateway.db import tenant_session
from gateway.routes.team_chats import group_files
from gateway.team_channels import answers, chat_admin

_log = get_logger("gateway.team_chats.sweep")

#: The time between two sweeps, in seconds.
SWEEP_EVERY_S = 3600
#: The most rows that one transaction deletes.
BATCH = 1000
#: The most batches of one group in one pass. The next pass goes on.
MAX_BATCHES = 200


async def _delete_batch(organization_id: str, channel_id: str, days: int) -> int:
    async with tenant_session(organization_id) as db:
        return await chat_admin.delete_older(db, channel_id, days, limit=BATCH)


async def sweep_org(organization_id: str) -> int:
    """Delete the old messages of ONE org. Returns the count."""
    async with tenant_session(organization_id) as db:
        periods = await chat_admin.periods(db)
        await answers.delete_old(db)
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

    deleted = objects = 0
    orgs = await _organization_ids()
    for org in orgs:
        try:
            deleted += await sweep_org(org)
        except Exception as exc:
            _log.warning("team_chats.sweep_org_failed", organization_id=org,
                         error_type=type(exc).__name__)
    # After the messages of EVERY org: a store that hangs delays no delete above.
    for org in orgs:
        try:
            objects += await group_files.sweep_objects(org)
        except Exception as exc:
            _log.error("team_chats.sweep_files_failed", organization_id=org,
                       error_type=type(exc).__name__)
    if deleted or objects:
        _log.info("team_chats.swept", rows=deleted, objects=objects)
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
