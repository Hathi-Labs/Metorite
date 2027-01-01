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

#: Each job, as a path under ``gateway``. ⚠️ Do not write a dotted module name
#: as a string here. ``scripts/affected_tests.py`` reads such a string as an
#: import of this conftest helper, and then most changes pick the whole suite.
_PATHS = (
    "agent_run_sweep",
    "calendar_sync/scheduler",
    "crm_sync/salesforce_scheduler",
    "crm_sync/scheduler",
    "datasets/sweep",
    "github_reconcile_loop",
    "jobs/worker",
    "kb_index/sweep",
    "kb_sync/scheduler",
    "my_day_loop",
    "package_host/expiry_loop",
    "reach/card_push",
    "reach/loop",
    "reminders/loop",
    "routes/crm/form_mail_job",
    "routes/crm/sync_zoho",
    "routes/email/automation/send_later",
    "routes/knowledge/proposal_expiry",
    "studio/backups_loop",
    "studio/files_sweep",
    "studio/record_vectors",
)
MODULES = tuple("gateway." + path.replace("/", ".") for path in _PATHS)


def reset() -> None:
    """Give each imported job a fresh event when its flag is set. It imports
    nothing."""
    for name in MODULES:
        module = sys.modules.get(name)
        flag = getattr(module, "_stopping", None)
        if flag is not None and flag.is_set():
            module._stopping = asyncio.Event()
