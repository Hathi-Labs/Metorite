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

SEM-16a (task 3746, §10.14): :func:`request_profile` is the door of the
admin's "Read it again". It calls ``profile_job.request`` with ``ADMIN`` in
the same guard, so the panel route never imports ``profile_job`` either.

SEM-18b-1 (task 6384, §10.15 D-18b-6): :func:`queue_api_profile` is the door
of the three connect paths of an API template in
``routes/integrations_api_connect.py``. It calls ``profile_job.request`` with
``CONNECT`` in the same guard. The connection id comes from the saved row.

Fence: ``tests/unit/test_connection_profile_job.py`` (the import failure and
the fault cases of B10, the cases of the door of SEM-16a, and the API door
of SEM-18b-1).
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

#: The answers of :func:`request_profile`.
QUEUED = "queued"
LIVE = "live"
OFF = "off"
FAILED = "failed"

__all__ = ["APPROVE", "CONNECT", "FAILED", "LIVE", "OFF", "QUEUED", "queue_api_profile",
           "queue_profile", "request_profile"]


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


async def queue_api_profile(org: Any, connection_id: Any) -> bool:
    """Queue a profile of the API connection *connection_id* of *org*, due
    90 s later, with the key ``profile:<id>`` (SEM-18b-1, D-18b-6). True when
    a new job was queued.

    It never raises. A failed import of ``profile_job`` and a fault of the
    enqueue log ``connections.profile_job.queue_failed`` with the error
    class, and answer False. *org* comes from the session of the member, and
    *connection_id* from the row that the connect saved."""
    try:
        profile_job = importlib.import_module("gateway.connections.profile_job")
        done = await profile_job.request(org, connection_id, profile_job.CONNECT)
    except Exception as exc:
        _log.warning("connections.profile_job.queue_failed", reason=CONNECT,
                     error=type(exc).__name__)
        return False
    return done is not None and bool(done.created)


async def request_profile(org: Any, connection_id: Any) -> str:
    """Queue the admin's "Read it again" of the connection *connection_id*
    of *org*, due now, with the key ``profile:<id>:admin``.

    It answers :data:`QUEUED` for a new job, :data:`LIVE` when a live job
    already holds the key, :data:`OFF` when ``profile_job.request`` gives
    None (the worker or the flag is off, or the org holds no such
    connection), and :data:`FAILED` on a fault. It never raises. A fault
    logs ``connections.profile_job.request_failed`` with the error class
    only. *org* comes from the session of the member, and *connection_id*
    from the registry row of that org."""
    try:
        profile_job = importlib.import_module("gateway.connections.profile_job")
        done = await profile_job.request(org, connection_id, profile_job.ADMIN)
    except Exception as exc:
        _log.warning("connections.profile_job.request_failed", error=type(exc).__name__)
        return FAILED
    if done is None:
        return OFF
    return QUEUED if done.created else LIVE
