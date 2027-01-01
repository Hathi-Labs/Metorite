"""The daily delete of the enroll codes of machines (SRV-2a,
``metorite_forge.md`` §23.3 A).

A row of ``agent_enroll_code`` lives 7 days (``foreman_enroll.KEEP_DAYS``). The
prune job of the job worker runs :func:`prune_hook` once a day for each org, on
the tenant session of that org, as ``gateway/agent_log_prune.py`` does. It runs
while ``FORGE_ENROLL_ORGS`` is off too, so a closed flag leaves no row behind.

The hook never raises: a hook that raises fails the whole prune of the org. A
savepoint keeps the transaction usable after a failure, and the log names the
class only.

⚠️ The job worker runs only while ``JOB_QUEUE`` is on. ``gateway/main.py``
imports this module at start, so the hook is in place before the first tick.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from acb_auth import foreman_enroll
from acb_common import get_logger

_log = get_logger(__name__)


async def prune_hook(db: Any, today: date) -> None:
    """The ``worker.prune_hooks`` hook: delete the rows past their days."""
    try:
        async with db.begin_nested():
            deleted = await foreman_enroll.prune(db)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("enroll_code.prune_failed", error=type(exc).__name__)
        return
    if deleted:
        _log.info("enroll_code.pruned", deleted=deleted)


def register_prune() -> None:
    """Add :func:`prune_hook` to the prune of the job worker, once."""
    from gateway.jobs import worker

    if prune_hook not in worker.prune_hooks:
        worker.prune_hooks.append(prune_hook)


register_prune()
