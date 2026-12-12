"""Approved once: a member's card for one MCP operation holds for 30 days (task 6229).

Spec: ``project-docs/specs/agent_architecture.md`` §12.2, WS-8c item 38.
Owner request, 2026-12-12: an MCP that the member approved once needs no new
card for each call. The table is ``mcp_call_approvals`` (migration 770).

WHAT A ROW MEANS. One row holds one member, one server and one operation. The
operation is the ``operation_id`` of a ``call_operation``, else the remote tool
name. The server is the SHA-256 of its URL and its registry row id
(``mcp_op_class._identity``). A server that moves gets a new identity, so the
old row no longer matches and the card asks again.

WHO WRITES. :func:`remember` runs only after the member approved a card in a
run of that member. A denied card, an "always confirm" server, a run with no
member and a run that refuses cards (WhatsApp) never write and never read.
The gate (``_maf_mcp._McpPermissionGate``) holds those conditions.

THE READ FAILS CLOSED. :func:`is_remembered` answers True only on a clean read
of an active row. Any fault gives False, so the card asks as before. A false
"no" costs the member one tap. A false "yes" would run a write with no card.

R5. The org is the tenant that the run binds (``acb_common.db.current_tenant``).
The member is the verified member of the run (:func:`run_member`). Neither
comes from a tool argument or a request. The log lines hold the server and the
operation, cut to :data:`LOG_CUT`, and never the label.
"""
from __future__ import annotations

import hashlib
from typing import Any

import structlog

_log = structlog.get_logger(__name__)

#: How long an approval holds.
TTL_DAYS = 30
#: The longest label that the table keeps (display only).
LABEL_MAX = 200
#: The longest server or operation text in a log line.
LOG_CUT = 100

_UPSERT = """
INSERT INTO mcp_call_approvals
    (organization_id, member_email, server, server_identity, operation, label,
     approved_at, expires_at, withdrawn_at)
VALUES
    (CAST(:org AS uuid), :member, :server, :identity, :operation, :label,
     now(), now() + make_interval(days => :days), NULL)
ON CONFLICT (organization_id, member_email, server_identity, operation)
DO UPDATE SET server = EXCLUDED.server, label = EXCLUDED.label,
              approved_at = now(), expires_at = EXCLUDED.expires_at,
              withdrawn_at = NULL
"""

_ACTIVE = """
SELECT 1 FROM mcp_call_approvals
 WHERE organization_id = CAST(:org AS uuid)
   AND member_email = :member AND server_identity = :identity
   AND operation = :operation
   AND withdrawn_at IS NULL AND expires_at > now()
 LIMIT 1
"""


def run_member() -> str:
    """The verified member of this run, lower case, or "" when there is none.

    Only the run binding gives it, and only when the server verified it
    (``member_verified`` is "1", H-73). It never comes from a tool argument."""
    try:
        from acb_common import get_run_context

        rc = get_run_context() or {}
        if str(rc.get("member_verified")) != "1":
            return ""
        return str(rc.get("user") or "").strip().lower()
    except Exception:
        return ""


def bound_org() -> str:
    """The tenant that the run binds at the DB seam, or ""."""
    try:
        from acb_common.db import current_tenant

        return str(current_tenant() or "")
    except Exception:
        return ""


def identity_hash(owner: Any) -> str:
    """SHA-256 hex of the server identity (URL and registry row id)."""
    from orchestrator.mcp_op_class import _identity

    return hashlib.sha256(_identity(owner).encode("utf-8", "replace")).hexdigest()


def _session(org: str) -> Any:
    """A session of *org*. A seam for the tests."""
    from acb_common.db import tenant_session

    return tenant_session(org)


async def remember(org: str, member: str, owner: Any, server: str,
                   operation: str, label: str = "") -> bool:
    """Write or renew the approval. True when written. A fault logs and gives False."""
    try:
        if not (org and member and operation):
            return False
        from sqlalchemy import text

        async with _session(org) as db:
            await db.execute(text(_UPSERT), {
                "org": org, "member": member.strip().lower(),
                "server": str(server or "")[:200], "identity": identity_hash(owner),
                "operation": operation[:300],
                "label": (str(label or "").strip()[:LABEL_MAX] or None),
                "days": TTL_DAYS})
        _log.info("mcp.approval_remembered", server=str(server)[:LOG_CUT],
                  operation=operation[:LOG_CUT])
        return True
    except Exception as exc:
        _log.warning("mcp.approval_failed", step="remember", error=type(exc).__name__)
        return False


async def is_remembered(org: str, member: str, owner: Any, operation: str,
                        server: str = "") -> bool:
    """True when *member* holds an active approval of *operation* on this server.

    Active means not withdrawn and not expired. Any fault gives False."""
    try:
        if not (org and member and operation):
            return False
        from sqlalchemy import text

        async with _session(org) as db:
            found = (await db.execute(text(_ACTIVE), {
                "org": org, "member": member.strip().lower(),
                "identity": identity_hash(owner), "operation": operation[:300]},
            )).first() is not None
        if found:
            _log.info("mcp.approval_used", server=str(server)[:LOG_CUT],
                      operation=operation[:LOG_CUT])
        return found
    except Exception as exc:
        _log.warning("mcp.approval_failed", step="read", error=type(exc).__name__)
        return False
