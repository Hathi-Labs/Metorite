"""The retention of the change log of projects and tasks (WS-39 LOG-8, task 7220).

``project_management_app.md`` §3.8a.11: a row of ``pm_change_log`` stays for 365
days. The prune job of the job worker runs :func:`prune_hook` once a day for each
org, on the tenant session of that org. It runs only where ``JOB_QUEUE`` is on.

⚠️ **The private rows.** The restrictive policy of migration 912 hides them from
each read of the app, and a DELETE that names a column needs the read right. So
the hook opens ``app.change_log_all`` for its own statements only. All prune hooks
share one transaction, so it closes the setting again before it returns. A failure
rolls the savepoint back, and that closes the setting too.

The database holds the limit as well: ``pm_change_log_guard`` refuses the delete of
a younger row. So a wrong number here fails, and it deletes nothing.

The hook never raises, because a hook that raises fails the whole prune of the org.
``gateway/main.py`` imports this module at start.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from acb_common import get_logger
from sqlalchemy import text

_log = get_logger(__name__)

#: The days that a row stays. ``pm_change_log_guard`` (912) holds the same number.
RETENTION_DAYS = 365
#: The most rows that one statement deletes.
BATCH_ROWS = 5000
#: The most statements for one org in a day. The next day takes the rest.
MAX_BATCHES = 20

_OPEN_SQL = "SELECT set_config('app.change_log_all', :value, true)"

#: The organization stands in both parts, so a session that bypasses row security
#: deletes the rows of the bound org only (R5). ``now()`` is never after the clock
#: that the guard reads, so the guard takes each row that this picks.
PRUNE_SQL = """
DELETE FROM pm_change_log
 WHERE organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)
   AND seq IN (
       SELECT l.seq FROM pm_change_log l
        WHERE l.organization_id =
              CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)
          AND l.at <= now() - make_interval(days => :days)
        ORDER BY l.at
        LIMIT :most)
"""


async def prune(db: Any) -> int:
    """Delete the rows of the bound org that are past the year. The count of the
    rows that went, private rows too."""
    await db.execute(text(_OPEN_SQL), {"value": "on"})
    deleted = 0
    for _ in range(MAX_BATCHES):
        result = await db.execute(
            text(PRUNE_SQL), {"days": RETENTION_DAYS, "most": BATCH_ROWS})
        gone = int(result.rowcount or 0)
        deleted += gone
        if gone < BATCH_ROWS:
            break
    await db.execute(text(_OPEN_SQL), {"value": ""})
    return deleted


async def prune_hook(db: Any, today: date) -> None:
    """The ``worker.prune_hooks`` hook. The line shows on a day with no old row too,
    because the first year has none and the line is the proof that the job runs."""
    try:
        async with db.begin_nested():
            deleted = await prune(db)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("change_log.prune_failed", error=type(exc).__name__)
        return
    _log.info("change_log.pruned", deleted=deleted)


def register_prune() -> None:
    """Add :func:`prune_hook` to the prune of the job worker, once."""
    from gateway.jobs import worker

    if prune_hook not in worker.prune_hooks:
        worker.prune_hooks.append(prune_hook)


register_prune()
