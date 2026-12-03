"""The guarded door of the profile producers (WS-SEM SEM-13e-3, task 4509).

Spec: ``project-docs/specs/semantic_model.md`` §10.10, decision 9.

The register route, the OAuth callback and the approve route call
:func:`queue_profile` after the write of the member committed. It imports
``connections/profile_job.py`` and calls ``profile_job.after_save`` inside
ONE guard. So a fault of the import chain (``profile_job``, ``profiler``,
``profiler_decide``, ``decide_features``, ``crm_sync.map_pipeline``) or of
the enqueue never changes the answer of the member. The guard logs the class
of the error only.

⚠️ This module imports only ``importlib`` and ``acb_common`` at import, so it
cannot fail to import when ``profile_job`` does. Do not add an import of a
gateway module here. A route imports this module, never ``profile_job``.

Fence: ``tests/unit/test_connection_profile_job.py`` (the import failure and
the fault cases of B10).
"""

from __future__ import annotations

import importlib
from typing import Any

from acb_common import get_logger

_log = get_logger("connections.profile_trigger")

#: The reasons of a producer. ``profile_job.CONNECT`` and
#: ``profile_job.APPROVE`` hold the same words, and a test checks it.
CONNECT = "connect"
APPROVE = "approve"

__all__ = ["APPROVE", "CONNECT", "queue_profile"]


async def queue_profile(org: Any, server: str, reason: str) -> bool:
    """Queue a profile of the MCP server *server* of *org*, due 90 s later.
    True when a new job was queued.

    It never raises. A failed import of ``profile_job`` and a fault of the
    enqueue log ``connections.profile_job.queue_failed`` with the error
    class, and answer False. *org* comes from the session of the member."""
    try:
        profile_job = importlib.import_module("gateway.connections.profile_job")
        return bool(await profile_job.after_save(org, server, reason))
    except Exception as exc:
        _log.warning("connections.profile_job.queue_failed", reason=reason,
                     error=type(exc).__name__)
        return False
