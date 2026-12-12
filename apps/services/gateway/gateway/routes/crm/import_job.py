"""CRM · the job of the imports (CRX-2, slice 6a). Spec ``crm_complete.md`` §12 6a.

One loop, two works, for the imports and the bulk edits (CRX 6c):

* **Each minute**, for each org on ``CRM_IMPORT_ORGS`` or ``CRM_BULK_EDIT_ORGS``: go on with a run that has
  no writer. A restart of the gateway ends each writer, and a release restarts it.
* **Once a day**, for EACH org, also one off the list: ``imports.clean_up`` and
  ``recycle.clean_up`` (6d). The rows of a file and a deleted record are personal data,
  so a flag that goes off does not keep them. One that fails never stops the other one.

Each org works in its own ``tenant_session``, bound here, and one that fails never
stops the next one. Fence: ``tests/unit/test_crm_imports_r8.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import time

from acb_common import get_logger
from acb_common.db import bind_tenant, release_tenant
from gateway.routes.crm import flags, imports, recycle

_log = get_logger("crm.import_job")

TICK_SECONDS = 60
CLEAN_SECONDS = 24 * 3600

_task: asyncio.Task[None] | None = None


async def _orgs() -> list[str]:
    from email_ingestion.scheduler import _list_organizations

    return await _list_organizations()


async def _clean(org: str) -> None:
    for work in (imports.clean_up, recycle.clean_up):
        try:
            await work(org)
        except Exception as exc:
            _log.warning("crm.import_job.clean_failed", work=work.__module__,
                         error_class=type(exc).__name__)


async def run_tick(*, clean: bool) -> None:
    """One pass. A tick that does not clean reads nothing while the list is empty."""
    if not clean and not (flags.import_listed() or flags.bulk_edit_listed()):
        return
    for org in await _orgs():
        token = bind_tenant(org)
        try:
            if clean:
                await _clean(org)
            if flags.import_allowed(org) or flags.bulk_edit_allowed(org):
                await imports.resume_lost(org)
        except Exception as exc:
            _log.warning("crm.import_job.org_failed", error_class=type(exc).__name__)
        finally:
            release_tenant(token)


async def _loop() -> None:
    cleaned: float | None = None
    while True:
        clean = cleaned is None or time.monotonic() - cleaned >= CLEAN_SECONDS
        try:
            await run_tick(clean=clean)
            if clean:
                cleaned = time.monotonic()
        except Exception as exc:
            _log.warning("crm.import_job.loop_error", error_class=type(exc).__name__)
        await asyncio.sleep(TICK_SECONDS)


async def start_import_loop() -> bool:
    """Start the job. Idempotent."""
    global _task
    if _task is None or _task.done():
        _task = asyncio.get_running_loop().create_task(_loop(), name="crm-import-job")
    return True


async def stop_import_loop() -> None:
    """Stop the job. Safe when it never started. A run that is cut in a batch
    loses that batch only, and the next start goes on with it."""
    global _task
    task, _task = _task, None
    if task is not None and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


__all__ = ["run_tick", "start_import_loop", "stop_import_loop"]
