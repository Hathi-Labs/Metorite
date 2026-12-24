"""Action Broker — the ONE component allowed to write back to source systems.

Every outward write (Zoho / Odoo / email) is meant to flow through
here so it is authority-gated and audited (root ``AGENTS.md`` non-negotiable #4).

This module now provides the real decision + execution core:

* :func:`decide_disposition` — the authority-tier policy (pure): given an actor's
  authority and whether the action is destructive/outward-facing, decide whether
  it auto-applies, needs a human, or is rejected. Destructive actions FAIL CLOSED
  (need a human) unless the authority is explicitly ``autonomous`` — mirroring the
  harness rule in ``AGENTS.md``.
* :func:`register_action_handler` / :func:`execute` — a fail-closed executor
  registry. A real source-of-truth write happens ONLY inside a registered
  handler, and an action with no handler is REFUSED (never silently applied).

This module itself registers nothing — handlers are wired in by the gateway at
startup / import (six sites as of 2026-08-05: task writes, workflow
resume, WhatsApp broadcast, two app-tool actions, and the CRM's three
``crm.zoho_*`` sync pushes). It is therefore **live**, not inert:
``pending_actions`` persistence, the Control Plane approval binding
(gateway ``routes/actions.py``) and the task-write reroute all shipped
2026-07-13.

Remaining per FOUNDATION_BUILDOUT_CHECKLIST §BO-1 — **corrected 2026-08-11; the
first two below read as open for a day after they shipped, and this is the
canonical file for the subsystem, so keep it true:**

* ✅ **BO-1a** (2026-08-11) — every gated action name had a handler. The
  task connector side of it is gone: D52 emptied the connector registry, and
  S8 PR 1 (2026-09-23) deleted ``routes/tasks/providers.py`` and
  ``broker_handlers.py``. ``tests/unit/test_no_task_provider_connectors.py``
  keeps them deleted.
* ✅ **BO-1b** (2026-08-11) — a broker-QUEUED push wrote
  ``sync_state='awaiting_approval'`` instead of a false ``'synced'``. The
  push path went with the retired task store (S8 PR 1).
* ☐ **BO-1d** — the three task callers that indexed the pending marker as a
  result (``accounts.py``, ``items.py::_push_patch_upstream``, and the
  ClickUp arm of ``planning.py``) are deleted. The rule stays: any new caller
  of a gated write must read the marker before it indexes the result. The
  ``ACTION_BROKER_ENFORCE`` flip stays owner-gated.
* ☐ **BO-1c** — email writes do not route through here at all.

⚠️ **A Zoho write client now exists** (2026-08-05, WS-26b —
``ingestion/sources/zoho/writer.py``), so the ``"zoho.email"`` example below is
no longer purely illustrative. It is reached only through
``gateway/routes/crm/broker_handlers.py``'s gate, all three of its actions have
registered handlers, and it is dormant until ``CRM_ZOHO_SYNC`` is turned on.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from acb_audit import AuditEvent, record, refuse_tenantless
from acb_common import db_busy, get_logger
from acb_common.failure_fingerprint import code_site_of
from acb_common.failure_log import door_surface, record_tool_failure
from acb_common.no_person import NO_PERSON_PRESENT, no_person_present, no_person_refusal

_log = get_logger("action_broker")


def _audit(event: AuditEvent) -> None:
    """Record one broker event in the BOUND tenant (task 2189).

    Each broker event belongs to the tenant whose action it is. ``propose:*``
    even carries that tenant's payload. So this stamps ``organization_id`` from
    ``current_tenant()``, the same value that the queue's ``tenant_session``
    binds. It never reads a proposal or payload field (R5). With no bound
    tenant and ``ACB_GRAPH_TENANT_BIND`` on, ``refuse_tenantless`` skips the
    row, so it can never land under the operator org. The structlog line of
    the skip keeps the trail. Fence:
    ``tests/unit/test_action_broker_audit_org_r8.py``.
    """
    from acb_common.db import current_tenant

    org = current_tenant()
    event.organization_id = str(org) if org else None
    if refuse_tenantless(event):
        return
    record(event)


class AuthorityTier(StrEnum):
    READ = "read"
    SUGGEST = "suggest"
    SUGGEST_APPLY = "suggest+apply"
    AUTONOMOUS = "autonomous"


class Disposition(StrEnum):
    """What the broker decided to do with a proposed action."""

    AUTO_APPLY = "auto_apply"          # execute now (still audited)
    NEEDS_APPROVAL = "needs_approval"  # hold for a human in the approval inbox
    REJECTED = "rejected"              # not permitted at this authority tier


@dataclass(slots=True)
class ActionProposal:
    id: UUID
    actor: str            # e.g. "agent:delivery"
    action: str           # e.g. "zoho.email", "odoo.write"
    target: str           # e.g. "lead:<zoho_id>"
    payload: dict[str, Any]
    authority: AuthorityTier
    # Whether the action is destructive / outward-facing (irreversible or leaves
    # the system). Defaults True so an un-annotated action FAILS CLOSED.
    destructive: bool = True
    disposition: Disposition | None = None


def decide_disposition(
    authority: AuthorityTier, *, destructive: bool
) -> Disposition:
    """Pure authority-tier policy — the single place the rules live.

    * ``read``          → REJECTED (a read-only actor may not write).
    * ``autonomous``    → AUTO_APPLY (trusted to act without a human).
    * ``suggest``       → NEEDS_APPROVAL (always propose, never auto-apply).
    * ``suggest+apply`` → AUTO_APPLY for reversible/idempotent actions, but
      NEEDS_APPROVAL for destructive/outward-facing ones (fail closed).
    """
    if authority == AuthorityTier.READ:
        return Disposition.REJECTED
    if authority == AuthorityTier.AUTONOMOUS:
        return Disposition.AUTO_APPLY
    if authority == AuthorityTier.SUGGEST:
        return Disposition.NEEDS_APPROVAL
    # SUGGEST_APPLY
    return Disposition.NEEDS_APPROVAL if destructive else Disposition.AUTO_APPLY


def propose(
    actor: str,
    action: str,
    target: str,
    payload: dict[str, Any],
    authority: AuthorityTier = AuthorityTier.SUGGEST_APPLY,
    *,
    destructive: bool = True,
) -> ActionProposal:
    """Create an action proposal, compute its disposition, and audit it.

    Does NOT execute — the caller (or the approval flow) calls :func:`execute`
    once the proposal is auto-apply or human-approved. Persisting a
    ``needs_approval`` proposal to the queue is the pending follow-up (BO-1).
    """
    disposition = decide_disposition(authority, destructive=destructive)
    proposal = ActionProposal(
        id=uuid4(), actor=actor, action=action, target=target,
        payload=payload, authority=authority, destructive=destructive,
        disposition=disposition,
    )
    _audit(AuditEvent(
        actor=actor, action=f"propose:{action}", target=target,
        payload={
            "authority": authority.value,
            "disposition": disposition.value,
            "destructive": destructive,
            **payload,
        },
    ))
    return proposal


# ── Executor registry — the ONLY place a real source-of-truth write happens ──
# A handler performs the actual provider write for a given action name. Nothing
# is registered by default, so the broker cannot write anything until handlers
# are wired in (deliberately inert + non-breaking).
_HANDLERS: dict[str, Callable[[ActionProposal], Awaitable[Any]]] = {}


def register_action_handler(
    action: str, handler: Callable[[ActionProposal], Awaitable[Any]]
) -> None:
    """Register the write handler for *action* (e.g. ``"zoho.email"``)."""
    _HANDLERS[action] = handler


def clear_action_handlers() -> None:
    """Drop all registered handlers (used in tests)."""
    _HANDLERS.clear()


#: The reason of a refusal when no tenant is bound (task 2220).
TENANT_UNBOUND = "tenant_unbound"


async def execute(proposal: ActionProposal, *, member: str | None = None) -> dict[str, Any]:
    """Perform an auto-apply / approved proposal via its registered handler.

    Fails CLOSED:
    * with ``ACB_GRAPH_TENANT_BIND`` on and no bound tenant, nothing runs
      (task 2220). The audit row of the act would be skipped, and an outward
      write with no audit row breaks ``core_brief.md`` §8. It answers
      ``status: refused``, ``reason: tenant_unbound``. Only the
      ``audit.skipped_no_tenant`` and ``action_broker.tenant_unbound`` log
      lines record it, because no tenant exists to own a row;
    * a ``rejected`` proposal is never executed;
    * an action with no registered handler is REFUSED (never silently applied);
    the last two are audited. On success the handler's result is returned.

    ⚠️ The tenant is ``current_tenant()``, which only ``bind_tenant`` sets. A
    ``tenant_session(org)`` (``acb_common.db`` or ``acb_graph``) binds the GUC
    of its own connection only, so a caller with only that is refused. Fence:
    ``tests/unit/test_action_broker_execute_tenant_r8.py``.

    ``member`` is the person who decided the act. ``approve`` passes its
    ``reviewed_by``, from the session and never from the payload, and the
    ``execute:<action>`` row carries it as ``payload.member``. ``submit``'s
    auto-apply path passes none: no person decided that act.

    A handler that answers a dict with ``"ok": False`` has REFUSED the work, as
    ``workflow.resume_run`` does for a run that it will not resume (H-328). That
    is a failure, never a success: ``approve`` then marks the row ``failed`` and
    the approver reads the handler's error. Any other result is a success.
    """
    from acb_common.db import current_tenant

    org = current_tenant()
    unbound = AuditEvent(
        actor="system:action_broker",
        action=f"execute_refused:{proposal.action}",
        target=proposal.target,
        payload={"reason": TENANT_UNBOUND},
        organization_id=str(org) if org else None,
    )
    if refuse_tenantless(unbound):
        _log.warning("action_broker.tenant_unbound", op="execute",
                     action=proposal.action, target=proposal.target)
        return {
            "ok": False,
            "status": "refused",
            "reason": TENANT_UNBOUND,
            "error": "no tenant is bound, so the action did not run",
        }

    if proposal.disposition == Disposition.REJECTED:
        _audit(AuditEvent(
            actor="system:action_broker",
            action=f"execute_refused:{proposal.action}",
            target=proposal.target,
            payload={"reason": "rejected_by_authority"},
        ))
        return {"ok": False, "error": "rejected by authority policy"}

    handler = _HANDLERS.get(proposal.action)
    if handler is None:
        _audit(AuditEvent(
            actor="system:action_broker",
            action=f"execute_refused:{proposal.action}",
            target=proposal.target,
            payload={"reason": "no_handler"},
        ))
        return {
            "ok": False,
            "error": f"no handler registered for action {proposal.action!r}",
        }

    _audit(AuditEvent(
        actor="system:action_broker",
        action=f"execute:{proposal.action}",
        target=proposal.target,
        payload={
            "authority": proposal.authority.value,
            **({"member": member} if member else {}),
        },
    ))
    result = await handler(proposal)
    if isinstance(result, dict) and result.get("ok") is False:
        return {
            "ok": False,
            "error": str(result.get("error") or "the handler refused the action"),
            "result": result,
        }
    return {"ok": True, "result": result}


# ── Approval queue — persistence for NEEDS_APPROVAL proposals ─────────────────
# Mirrors ``pending_commit`` (self-mutation): a proposal the broker cannot
# auto-apply is parked in ``pending_actions`` until an operator approves it, at
# which point :func:`execute` runs the registered handler. Each write is
# best-effort and returns a sentinel (never raises) so a broker call is not lost
# on a DB blip.
#
# ⚠️ **Tenant-bound (H-201).** ``pending_actions`` has FORCE row level security.
# Every read and write opens ``acb_graph.tenant_session(org)``, the ONE sync GUC
# seam. ``org`` is the tenant the caller's context bound (``current_tenant()``,
# set by the auth dependency or by a job from its own record). It never comes
# from a proposal, a payload or a request field (R5 / R11). With no bound tenant
# a read answers empty, a write refuses, and ``action_broker.tenant_unbound``
# is logged. Nothing falls back to the unbound ``get_session``. The fence is
# ``tests/unit/test_action_broker_tenancy_r8.py``.


def _bound_tenant(op: str) -> str | None:
    """The tenant this broker call acts for, or ``None`` (logged)."""
    from acb_common.db import current_tenant

    org = current_tenant()
    if not org:
        _log.warning("action_broker.tenant_unbound", op=op)
        return None
    return str(org)


def enqueue(proposal: ActionProposal) -> str | None:
    """Persist *proposal* to ``pending_actions`` (status ``pending``).

    Returns the row id (the proposal's own UUID) or ``None`` if the DB write
    fails or no tenant is bound. Call this for a ``NEEDS_APPROVAL`` disposition.
    The row's ``organization_id`` comes from the GUC that ``tenant_session``
    sets, through the column's DEFAULT.
    """
    import json

    try:
        from acb_graph import tenant_session
        from sqlalchemy import text

        row_id = str(proposal.id)
        # With no tenant, ``tenant_session(None)`` raises ``TenantUnbound``
        # before it opens a connection, and the ``except`` below audits it.
        with tenant_session(_bound_tenant("enqueue")) as sess:
            sess.execute(
                text(
                    "INSERT INTO pending_actions "
                    "(id, actor, action, target, payload, authority, "
                    " destructive, disposition, status) "
                    "VALUES (:id, :actor, :action, :target, CAST(:payload AS jsonb), "
                    "        :authority, :destructive, :disposition, 'pending')"
                ),
                {
                    "id": row_id,
                    "actor": proposal.actor,
                    "action": proposal.action,
                    "target": proposal.target,
                    "payload": json.dumps(proposal.payload or {}),
                    "authority": proposal.authority.value,
                    "destructive": proposal.destructive,
                    "disposition": (proposal.disposition or Disposition.NEEDS_APPROVAL).value,
                },
            )
        _audit(AuditEvent(
            actor="system:action_broker",
            action=f"enqueue:{proposal.action}",
            target=proposal.target,
            payload={"pending_action_id": row_id, "authority": proposal.authority.value},
        ))
        return row_id
    except Exception as exc:  # best-effort: never lose the caller on a DB blip
        _audit(AuditEvent(
            actor="system:action_broker",
            action=f"enqueue_failed:{proposal.action}",
            target=proposal.target,
            payload={"error": str(exc)},
        ))
        return None


def list_pending() -> list[dict[str, Any]]:
    """Return the bound tenant's pending queue (newest first).

    ``[]`` on DB failure, and ``[]`` when no tenant is bound.
    """
    org = _bound_tenant("list_pending")
    if org is None:
        return []
    try:
        from acb_graph import tenant_session
        from sqlalchemy import text

        with tenant_session(org) as sess:
            rows = sess.execute(
                text(
                    "SELECT id, actor, action, target, payload, authority, "
                    "       destructive, disposition, status, created_at "
                    "FROM pending_actions WHERE status = 'pending' "
                    "ORDER BY created_at DESC"
                )
            ).mappings().all()
        return [dict(r) for r in rows]
    except Exception:
        return []


#: The most rows :func:`read_pending` returns.
READ_PENDING_MAX = 50


def read_pending(limit: int = READ_PENDING_MAX) -> list[dict[str, Any]]:
    """The bound tenant's pending queue, the longest wait first, ``limit`` rows.

    The sibling of :func:`list_pending` for a reader that must tell "empty"
    from "broken": the needs feed (``gateway/routes/shell/needs.py``). It
    RAISES when the database fails, so the feed reads ``failed`` and never a
    false ``ok``. It is bounded: at most ``READ_PENDING_MAX`` rows. With no
    bound tenant it answers ``[]``, as :func:`list_pending` does.
    """
    org = _bound_tenant("read_pending")
    if org is None:
        return []
    from acb_graph import tenant_session
    from sqlalchemy import text

    size = max(1, min(int(limit), READ_PENDING_MAX))
    with tenant_session(org) as sess:
        rows = sess.execute(
            text(
                "SELECT id, actor, action, target, payload, authority, "
                "       destructive, disposition, status, created_at "
                "FROM pending_actions WHERE status = 'pending' "
                "ORDER BY created_at ASC, id LIMIT :limit"
            ),
            {"limit": size},
        ).mappings().all()
    return [dict(r) for r in rows]


#: The statuses of an action that a person decided. ``approved`` runs now,
#: ``applied`` ran and ``rejected`` never runs. ``failed`` is not here: the
#: handler refused the work, or it stopped with an error and the outcome is
#: unknown (AP-BUG-4). A person must look, so nothing was handled.
DECIDED_STATUSES: tuple[str, ...] = ("approved", "applied", "rejected")
#: The most rows :func:`read_decided` returns.
READ_DECIDED_MAX = 15


def read_decided(since: datetime, limit: int = READ_DECIDED_MAX) -> list[dict[str, Any]]:
    """The bound tenant's actions decided at or after ``since``, the newest first.

    The sibling of :func:`read_pending` for the shell's Handled group
    (``my_day_feed.md`` MD-2c). ``reviewed_at`` is the decision: approve and
    reject stamp it, and the later ``applied`` keeps it. ``reviewed_by`` is
    who decided. It RAISES when the database fails, so the group reads a
    failure and never a false empty. With no bound tenant it answers ``[]``.
    No index serves it: the tenant, the status and ``READ_DECIDED_MAX`` rows
    bound it.
    """
    org = _bound_tenant("read_decided")
    if org is None:
        return []
    from acb_graph import tenant_session
    from sqlalchemy import text

    size = max(1, min(int(limit), READ_DECIDED_MAX))
    statuses = ", ".join(f"'{s}'" for s in DECIDED_STATUSES)
    with tenant_session(org) as sess:
        rows = sess.execute(
            text(
                "SELECT id, actor, action, target, payload, status, "
                "       reviewed_by, reviewed_at "
                f"FROM pending_actions WHERE status IN ({statuses}) "
                "AND reviewed_at >= :since "
                "ORDER BY reviewed_at DESC, id LIMIT :limit"
            ),
            {"since": since, "limit": size},
        ).mappings().all()
    return [dict(r) for r in rows]


def _load_proposal(action_id: str) -> tuple[ActionProposal | None, str | None]:
    """Load a queued row and rebuild its :class:`ActionProposal` + current status.

    The read sees only the bound tenant's rows. Another tenant's id, or no
    bound tenant, reads as ``(None, None)``, so :func:`approve` runs nothing.
    """
    from acb_graph import tenant_session
    from sqlalchemy import text

    org = _bound_tenant("load_proposal")
    if org is None:
        return None, None
    with tenant_session(org) as sess:
        row = sess.execute(
            text(
                "SELECT id, actor, action, target, payload, authority, "
                "       destructive, disposition, status "
                "FROM pending_actions WHERE id = :id"
            ),
            {"id": action_id},
        ).mappings().first()
    if row is None:
        return None, None
    proposal = ActionProposal(
        id=UUID(str(row["id"])),
        actor=row["actor"],
        action=row["action"],
        target=row["target"],
        payload=row["payload"] or {},
        authority=AuthorityTier(row["authority"]),
        destructive=row["destructive"],
        disposition=Disposition(row["disposition"]),
    )
    return proposal, row["status"]


def _mark(
    action_id: str, status: str, *, reviewed_by: str | None = None,
    result: dict[str, Any] | None = None, only_from: str | None = None,
) -> int:
    """Update a queued row's status (+ reviewer / result). Best-effort.

    Returns the number of rows it changed, 0 when it changed none. With
    ``only_from`` it changes the row only while it still has that status, so a
    late reject cannot rewrite an action that already ran (review, 2026-10-09).

    The UPDATE reaches only the bound tenant's rows. With no bound tenant it
    changes nothing.
    """
    import json

    org = _bound_tenant("mark")
    if org is None:
        return 0
    try:
        from acb_graph import tenant_session
        from sqlalchemy import text

        reviewed_at_expr = "now()" if reviewed_by is not None else "reviewed_at"
        guard = " AND status = :only_from" if only_from is not None else ""
        with tenant_session(org) as sess:
            res = sess.execute(
                text(
                    "UPDATE pending_actions SET status = :status, "
                    "reviewed_by = COALESCE(:reviewed_by, reviewed_by), "
                    f"reviewed_at = {reviewed_at_expr}, "
                    "result = CAST(:result AS jsonb) "
                    f"WHERE id = :id{guard}"
                ),
                {
                    "id": action_id,
                    "status": status,
                    "reviewed_by": reviewed_by,
                    "result": json.dumps(result) if result is not None else None,
                    "only_from": only_from,
                },
            )
            return int(getattr(res, "rowcount", 0) or 0)
    except Exception as exc:
        # The class only: a database error can quote the parameters.
        _log.warning("action_broker.mark_failed", action_id=action_id, status=status,
                     error_type=type(exc).__name__)
        return 0


def _refuse_no_person(act: str, action_id: str, reviewed_by: str) -> dict[str, Any] | None:
    """The refusal of a run with no person present, or ``None`` (AUTO-7a).

    A marked run cannot settle a ``pending_actions`` row, so text in a page
    or a mail cannot approve its own write (``proactive_agent.md`` §4.2). It
    reads nothing and writes no row. The audit records the refusal.
    """
    if not no_person_present():
        return None
    _log.warning("action_broker.no_person_refused", act=act, action_id=action_id)
    _audit(AuditEvent(
        actor="system:action_broker",
        action=f"{act}_refused",
        target=action_id,
        payload={"reason": NO_PERSON_PRESENT, "reviewed_by": reviewed_by},
    ))
    return no_person_refusal()


def reject(action_id: str, reviewed_by: str) -> dict[str, Any]:
    """Reject a pending action — it is never executed. Audited.

    It answers ``ok: False`` when no pending row of the bound tenant has that
    id: another tenant's id, a missing id, or an action already decided. It
    used to answer ``ok`` for all three (review, 2026-10-09). A run with no
    person present gets a refusal (:func:`_refuse_no_person`).
    """
    refused = _refuse_no_person("reject", action_id, reviewed_by)
    if refused is not None:
        return refused
    if not _mark(action_id, "rejected", reviewed_by=reviewed_by, only_from="pending"):
        return {"ok": False, "error": f"no pending action {action_id!r}"}
    _audit(AuditEvent(
        actor=reviewed_by,
        action="action_rejected",
        target=action_id,
        payload={},
    ))
    return {"ok": True, "status": "rejected", "action_id": action_id}


#: What a person reads after a handler raised or a cancel stopped it. An
#: outside act can come before the raise, so it never says that nothing ran.
STOPPED_WITH_ERROR = (
    "This action stopped with an error. It may have run. "
    "Check the result before you do it again."
)
#: What a person reads when :func:`approve` did not get the row.
CLAIM_LOST = (
    "This action is already decided, or it could not be saved. "
    "This request did nothing. Refresh and look again."
)


def _settle(action_id: str, action: str, status: str, result: dict[str, Any]) -> None:
    """Write the final status of an action that :func:`approve` claimed.

    It changes the row only while it is ``approved``. The value of a handler,
    or its own error, can be one that JSON or ``jsonb`` refuses. The status is
    true all the same, so a last write keeps it and drops both. Before that, the
    full result gets a second try, because a fault can be short. The guard on
    ``approved`` makes each write happen once at most. When no write changes
    the row, one log line names the action. The row is then still ``approved``, or
    an earlier write landed and its answer was lost.
    """
    for _ in range(2):
        if _mark(action_id, status, result=result, only_from="approved"):
            return
    bare = {k: v for k, v in result.items()
            if k != "result" and (k != "error" or v == STOPPED_WITH_ERROR)}
    if bare != result:
        bare["result_not_stored"] = True
        if _mark(action_id, status, result=bare, only_from="approved"):
            _log.warning("action_broker.result_not_stored",
                         action=action, action_id=action_id, status=status)
            return
    _log.error("action_broker.settle_failed",
               action=action, action_id=action_id, status=status)


def _settle_stopped(
    action_id: str, action: str, exc: BaseException, cause: str,
) -> dict[str, Any]:
    """Mark a claimed action ``failed`` after its handler stopped. Never awaits.

    The text of ``exc`` can hold a provider answer or a person's data. So it
    goes nowhere, and the log line holds the class and the code site only. The
    route answers 200, so the gateway door (D1) sees no error. Site D3 writes
    that failure here (``tool_failure_log.md`` §4.2).
    """
    # The row comes first, so no fault of the trace can leave it ``approved``.
    _settle(action_id, action, "failed", {
        "ok": False, "error": STOPPED_WITH_ERROR, "outcome": "unknown", "cause": cause,
    })
    _log.error("action_broker.handler_failed", action=action, action_id=action_id,
               error_type=type(exc).__name__, code_site=code_site_of(exc))
    # A refused connection is an outage and no error of the code. A connection
    # that closed on the way can hide an act that ran, so its record stays.
    outage = db_busy.is_db_unavailable(exc) and not db_busy.is_connection_closed(exc)
    if cause == "error" and not outage:
        # The surface comes from the rule of the door. The approvals page sends no actor.
        record_tool_failure(exc, source="door_5xx", error_code="unhandled_500",
                            tool=action, surface=door_surface(""))
    return {"ok": False, "status": "failed", "action_id": action_id,
            "error": STOPPED_WITH_ERROR}


async def approve(action_id: str, reviewed_by: str) -> dict[str, Any]:
    """Approve a pending action and execute it via its registered handler.

    Fails CLOSED (AP-BUG-4, ``waiting_on_me.md`` §8):

    * a missing or non-pending row is not run;
    * the row moves from ``pending`` to ``approved`` before the handler runs.
      When that claim changes no row, another approve has it or the write
      failed. Then nothing runs;
    * a handler that answers ``ok: False`` marks the row ``failed`` with its
      own error;
    * a handler that raises marks the row ``failed`` with fixed words, because
      the act may have run. ``execute`` and ``submit`` still let a raise pass;
    * a cancel does the same, and then the cancel goes on to the caller.

    No path puts a row back to ``pending``. A killed process, or a claim whose
    answer from the database is lost, can still leave a row ``approved``, and
    nobody can run that row again. The handler result is
    persisted. A run with no person present gets a refusal
    (:func:`_refuse_no_person`).
    """
    refused = _refuse_no_person("approve", action_id, reviewed_by)
    if refused is not None:
        return refused
    proposal, status = _load_proposal(action_id)
    if proposal is None:
        return {"ok": False, "error": f"no pending action {action_id!r}"}
    if status != "pending":
        return {"ok": False, "error": f"action {action_id!r} is {status}, not pending"}

    if not _mark(action_id, "approved", reviewed_by=reviewed_by, only_from="pending"):
        _log.warning("action_broker.claim_lost", action=proposal.action, action_id=action_id)
        return {"ok": False, "action_id": action_id, "error": CLAIM_LOST}
    try:
        res = await execute(proposal, member=reviewed_by)
    except asyncio.CancelledError as exc:
        _settle_stopped(action_id, proposal.action, exc, "interrupted")
        raise
    except Exception as exc:
        return _settle_stopped(action_id, proposal.action, exc, "error")
    if res.get("ok"):
        _settle(action_id, proposal.action, "applied", res)
        return {"ok": True, "status": "applied", "action_id": action_id, "result": res.get("result")}
    _settle(action_id, proposal.action, "failed", res)
    return {"ok": False, "status": "failed", "action_id": action_id, "error": res.get("error")}


async def submit(proposal: ActionProposal) -> dict[str, Any]:
    """Route a proposal by its disposition — the one entry point callers use.

    * ``AUTO_APPLY``     → execute now (still audited).
    * ``NEEDS_APPROVAL`` → enqueue for a human; nothing is written yet.
    * ``REJECTED``       → refused (audited by ``execute``).
    """
    disposition = proposal.disposition or decide_disposition(
        proposal.authority, destructive=proposal.destructive
    )
    if disposition == Disposition.AUTO_APPLY:
        res = await execute(proposal)
        return {"status": "applied" if res.get("ok") else "failed",
                "disposition": disposition.value, **res}
    if disposition == Disposition.NEEDS_APPROVAL:
        action_id = enqueue(proposal)
        return {"ok": True, "status": "pending", "disposition": disposition.value,
                "action_id": action_id}
    # REJECTED
    res = await execute(proposal)  # execute() refuses + audits a rejected proposal
    return {"status": "rejected", "disposition": disposition.value, **res}
