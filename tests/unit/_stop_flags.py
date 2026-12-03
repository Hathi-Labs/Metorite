"""The stop flags of the gateway jobs, cleared before each test (task 4982).

Each job below keeps a module-wide ``_stopping`` event. The gateway lifespan
sets it on shutdown, and only the next start of the job clears it. A test that
runs the lifespan leaves the flag set in its worker process. A later test that
calls the job then gets no work done and no log line. So the result depended on
which tests shared a worker.

Production is not affected: a process stops its jobs once, and then it exits.

Fence: ``test_stop_flags.py`` fails when a job declares such a flag and this
list does not name it.
"""
from __future__ import annotations

import asyncio
import sys

MODULES = (
    "gateway.agent_run_sweep",
    "gateway.calendar_sync.scheduler",
    "gateway.crm_sync.salesforce_scheduler",
    "gateway.crm_sync.scheduler",
    "gateway.github_reconcile_loop",
    "gateway.jobs.worker",
    "gateway.kb_index.sweep",
    "gateway.kb_sync.scheduler",
    "gateway.my_day_loop",
    "gateway.package_host.expiry_loop",
    "gateway.reach.loop",
    "gateway.reminders.loop",
    "gateway.routes.crm.sync_zoho",
    "gateway.routes.email.automation.send_later",
    "gateway.routes.knowledge.proposal_expiry",
)


def reset() -> None:
    """Give each imported job a fresh event when its flag is set. It imports
    nothing."""
    for name in MODULES:
        module = sys.modules.get(name)
        flag = getattr(module, "_stopping", None)
        if flag is not None and flag.is_set():
            module._stopping = asyncio.Event()
