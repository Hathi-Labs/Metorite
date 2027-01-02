"""The end of agent sign-ins that nobody uses (WS-55 EA-20b and EA-20c, task 7332).

Spec: ``project-docs/specs/external_agent_access.md`` §10.10. A sign-in gets one
notice, and it ends 72 hours later at the earliest. A use after the notice keeps
it. ``agent_tokens.unused_signins_sql`` holds the one rule, and
``agent_tokens.settle_unused`` does each step under a lock, in its own short
transaction. This module only walks the organizations.

``agent_run_sweep.run_tick`` calls :func:`run` after the runs, so the sweep needs
``agent_run_sweep_enabled`` and ``agent_runs_enabled`` too. One pass each
:data:`EVERY_SECS` is enough, because the rule counts in days.

Dark behind ``AGENT_UNUSED_SIGNIN_ORGS`` (``agent_oauth.unused_signins_allowed``).
Off, it opens no session. Fence: ``tests/unit/test_agent_signin_sweep_r8.py``.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from acb_auth import agent_oauth, agent_tokens
from acb_common import get_logger

from gateway.routes.projects import filters

_log = get_logger("gateway.agent_signin_sweep")

#: Seconds between two passes of one process.
EVERY_SECS = 3600.0
#: The most sign-ins that one pass handles in one organization.
MAX_PER_ORG = 200
#: The actor of the audit row of an end.
ACTOR = "system:agent-signins"

_last: float | None = None


@dataclass
class Result:
    """What one pass did. A test reads it, and the log line prints it."""

    noticed: int = 0
    ended: int = 0
    failed: int = 0


def _audit_end(org: str, connection_id: str) -> None:
    """One audit row of an end. A failure only logs, as for a revoke by hand."""
    try:
        from acb_audit import AuditEvent, record

        record(AuditEvent(
            actor=ACTOR, action="agent_connection.revoke",
            target=f"agent_connection:{connection_id}",
            payload={"reason": agent_tokens.REVOKE_UNUSED}, organization_id=org))
    except Exception as exc:  # an audit backend that is down must not stop the pass
        _log.warning("agent_signin_sweep.audit_failed", error=type(exc).__name__)


async def run_org(org: str, result: Result, stopping: Callable[[], bool]) -> None:
    """One organization. Each sign-in has its own transaction, so one failure
    does not undo the others."""
    live_run = filters.live_run_sql("r")
    for connection_id in await agent_tokens.unused_due(org, live_run, limit=MAX_PER_ORG):
        if stopping():
            return
        try:
            step = await agent_tokens.settle_unused(org, connection_id, live_run)
        except Exception as exc:  # one sign-in must not hide the others
            result.failed += 1
            _log.warning("agent_signin_sweep.signin_failed", error=type(exc).__name__)
            continue
        if step == "notice":
            result.noticed += 1
        elif step == "end":
            result.ended += 1
            _audit_end(org, connection_id)


async def run(orgs: list[str], stopping: Callable[[], bool]) -> Result:
    """One pass over the organizations that the flag holds, at most once in
    :data:`EVERY_SECS`. It never raises, so the sweep of the runs goes on."""
    global _last
    result = Result()
    mine = [org for org in orgs if agent_oauth.unused_signins_allowed(org)]
    if not mine or (_last is not None and time.monotonic() - _last < EVERY_SECS):
        return result
    _last = time.monotonic()
    for org in mine:
        if stopping():
            break
        try:
            await run_org(org, result, stopping)
        except Exception as exc:  # one organization must not hide the others
            result.failed += 1
            _log.warning("agent_signin_sweep.org_failed", error=type(exc).__name__)
    if result.noticed or result.ended or result.failed:
        _log.info("agent_signin_sweep.pass", orgs=len(mine), noticed=result.noticed,
                  ended=result.ended, failed=result.failed)
    return result
