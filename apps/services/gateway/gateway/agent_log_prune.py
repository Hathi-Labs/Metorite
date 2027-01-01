"""The retention of the work log of an agent session (SRV-5a,
``metorite_forge.md`` §23.5 rule 5).

A row of ``pm_agent_run_log`` lives for the days of its organization: 1, 3, 7,
14 or 30 (the default). The prune job of the job worker runs :func:`prune_hook`
once a day for each org, on the tenant session of that org, as
``gateway/member_action_prune.py`` does. It runs while a switch is off too, so
an organization that turned the log off loses its rows on time.

The hook never raises: a hook that raises fails the whole prune of the org. A
savepoint keeps the transaction usable after a failure, and the log names the
class only.

⚠️ The job worker runs only while ``JOB_QUEUE`` is on. ``gateway/main.py``
imports this module at start, so the hook is in place before the first tick.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from acb_common import get_logger

_log = get_logger(__name__)


async def prune_hook(db: Any, today: date) -> None:
    """The ``worker.prune_hooks`` hook: delete the rows past their days."""
    from gateway.routes import foreman_log

    try:
        async with db.begin_nested():
            deleted = await foreman_log.prune(db)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("agent_log.prune_failed", error=type(exc).__name__)
        return
    if deleted:
        _log.info("agent_log.pruned", deleted=deleted)


def register_prune() -> None:
    """Add :func:`prune_hook` to the prune of the job worker, once."""
    from gateway.jobs import worker

    if prune_hook not in worker.prune_hooks:
        worker.prune_hooks.append(prune_hook)


register_prune()
