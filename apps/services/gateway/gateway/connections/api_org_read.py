"""The background org read of an API connection, with no member (API-10b).

Spec: ``project-docs/specs/api_connections.md`` §4.0, row API-10b. The graph
sweep of ``knowledge_graph.md`` KG-20 reads the Books customers of an org at
night. No member asks, so the chat routes (``routes/api_connections.py``)
cannot serve it. :func:`org_read` is that entry.

⚠️ **One caller.** KG-20 calls :func:`org_read` from its job
(``gateway/kb_entities/graph_connections.py``). It passes a session whose
each statement runs in its own short ``tenant_session``, so no transaction
stays open during the fetch. ``test_nothing_calls_org_read_yet`` refuses
each other caller.

**The steps.** It runs the same steps as the read route, and the egress steps
are the SAME functions (``gateway/connections/api_egress.py``):

1. The tenant. The org is the tenant of the session *db*. The caller's *org*
   must equal it, or the read refuses with ``tenant_mismatch``. No org comes
   from request input (R5).
2. The flag. ``API_CONNECTIONS_ORGS`` must list the org (``flag_off``).
3. The row: the org-scope ``api:<name>`` row, read in *db*, with a served
   status. A missing row, a bad name and an unknown template give
   ``not_found``.
4. The approved ops: ``connect.ops_approved`` (``operations_changed``), as
   in ``_resolve`` of the route (§2.2, D-API-10).
5. The class: class A only. A class B or C op and an unknown op give
   ``wrong_class`` and ``operation_not_found``. So it never writes.
6. The limits: one call of the org window of the per-minute limiter, in the
   API namespace of the route. Then one call of its own share of the daily
   budget (:data:`ORG_READ_SHARE_DIVISOR`), then one call of the daily budget
   of the connection.
7. Steps 5 to 9 of §2.3 through ``api_egress``: the arguments, the fresh
   credential, the host, the guard, the strips and the scrub.
8. One ``api.org_read`` log line: the org, the connection, the template, the
   op, the outcome, the upstream status, the time and the size. Never an
   argument value, a header or a token.

**The grant mark.** It checks no member grant, because no member exists.
Visibility is the job of the reader of the result: the graph hides a node
from a member without the grant (``routes/api_connections.py`` ``granted``,
the ``open`` reader of KG-20).

A refusal raises ``api_egress.Refused``. Its code names the reason, and no
field holds a credential.

Fences: ``tests/unit/test_api_org_read.py``,
``tests/unit/test_api_call_egress.py`` (one egress seam),
``tests/unit/test_api_connections_r8.py`` (R8) and
``tests/unit/test_api_no_env_credentials.py``.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, tenant_redis
from acb_common.api_connections_flag import api_connections_allowed

from gateway.connections import api as api_templates
from gateway.connections import api_egress, mcp_tools, store
from gateway.connections.api import call, connect
from gateway.connections.api.template import TEMPLATE_ID_PATTERN

_log = get_logger("gateway.api_org_read")

#: The namespace of the per-minute limiter. It is the one of the read route,
#: so the org window of an API holds across the chat and the background read.
API_NAMESPACE = api_egress.API_NAMESPACE

#: The namespace of the counter of the org read's own share of the budget.
SHARE_NAMESPACE = "api-budget-org-read"

#: The org read spends at most one part in this many of the connection's
#: daily budget (``call.daily_budget``). With 4, the members' chat calls
#: always keep three quarters of it, so a nightly graph pass can never starve
#: them. For Zoho Books the budget is 500, so the share is 125 calls: at 19
#: contacts a page, that reads about 2,375 customers in one night.
ORG_READ_SHARE_DIVISOR = 4

#: The statuses of a row that the org read serves (the ones of the route).
SERVED_STATUSES: tuple[str, ...] = (store.STATUS_CONNECTED, store.STATUS_NEEDS_RECONNECT)

_TEMPLATE_ID = re.compile(TEMPLATE_ID_PATTERN)


def org_read_share(daily_budget: int) -> int:
    """The calls of one UTC day that the org read may spend (at least one)."""
    return max(1, daily_budget // ORG_READ_SHARE_DIVISOR)


# ── Seams that a test replaces ──────────────────────────────────────────────


def _redis() -> tenant_redis.TenantRedis:
    """The tenant-prefixed client of the daily budget."""
    return tenant_redis.get_tenant_redis()


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def _session_org(db: Any) -> str:
    """The tenant of the session *db*: the ``app.tenant_id`` that
    ``tenant_session`` sets with ``SET LOCAL``. Empty when none is set."""
    from sqlalchemy import text

    result = await db.execute(text("SELECT current_setting('app.tenant_id', true)"))
    return str(result.scalar() or "")


# ── The entry ───────────────────────────────────────────────────────────────


async def _spend(org: str, row: store.Connection, budget: int) -> None:
    """Step 6: the org window, then the share, then the connection budget.

    The share counts first, so a read past its share never spends a call of
    the connection budget that the members use.
    """
    try:
        # The org window of the API namespace has its own cap (task 5428).
        await mcp_tools._spend_org(org, namespace=API_NAMESPACE,
                                   org_cap=api_egress.API_ORG_CALLS_PER_MINUTE)
    except mcp_tools.LiveLimited as exc:
        raise api_egress.Refused(429, "rate_limit", retry_after=exc.retry_after) from None
    except mcp_tools.ListFailed:
        raise api_egress.Refused(503, "limiter_unavailable") from None
    now = _utcnow()
    await api_egress.spend_day(org, _redis, now, namespace=SHARE_NAMESPACE,
                               counter=str(row.id), cap=org_read_share(budget),
                               code="org_read_share")
    await api_egress.spend_day(org, _redis, now, namespace=api_egress.BUDGET_NAMESPACE,
                               counter=str(row.id), cap=budget, code="daily_budget")


async def org_read(db: Any, org: str, name: str, op: str,
                   args: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run ONE class A op of the connection *name* of the org of *db*.

    *db* is a ``tenant_session`` of the job's org, and *org* is that org. It
    returns ``{"connection", "op", "status", "data"}``, as the read route
    does. Each refusal raises ``api_egress.Refused`` and sends nothing. The
    module docstring holds the steps and the grant rule.
    """
    started = time.monotonic()
    record = api_egress.Record()
    row: store.Connection | None = None
    template = None
    op_name = op if isinstance(op, str) else ""
    outcome = "ok"
    try:
        tenant = await _session_org(db)
        if not org or not tenant or str(org).strip().lower() != tenant.strip().lower():
            raise api_egress.Refused(403, "tenant_mismatch")
        if not api_connections_allowed(tenant):
            raise api_egress.Refused(404, "flag_off")
        if not isinstance(name, str) or not _TEMPLATE_ID.fullmatch(name):
            raise api_egress.Refused(404, api_egress.NOT_FOUND)
        row = await store.get(db, tenant, f"api:{name}", api_egress.OWNING_APP)
        template = api_templates.template(name)
        if template is None or row is None or row.status not in SERVED_STATUSES:
            raise api_egress.Refused(404, api_egress.NOT_FOUND)
        if not connect.ops_approved(template, row.provider_meta):
            raise api_egress.Refused(409, "operations_changed")
        found = template.op(op_name)
        if found is None:
            raise api_egress.Refused(404, "operation_not_found")
        if found.cls != "A":
            raise api_egress.Refused(403, "wrong_class")
        if not isinstance(args, dict | None):
            raise api_egress.Refused(422, "bad_argument", why="not_an_object")
        call_args = dict(args or {})
        api_egress.check_args(template, found, call_args)
        await _spend(tenant, row, call.daily_budget(template))
        ready = await api_egress.ready(tenant, template, row, found)
        data = await api_egress.fetch(ready, call_args, record)
        record.status = 200
        return {"connection": template.id, "op": found.name,
                "status": record.upstream, "data": data}
    except api_egress.Refused as exc:
        record.status = exc.status
        outcome = exc.code
        raise
    except Exception:
        record.status = 500
        outcome = "error"
        raise
    finally:
        _log.info(
            "api.org_read",
            org=str(org or ""),
            connection=str(row.id) if row is not None else "",
            template=template.id if template is not None else "",
            op=op_name if template is not None and template.op(op_name) is not None else "",
            outcome=outcome,
            status=record.status,
            upstream=record.upstream,
            ms=int((time.monotonic() - started) * 1000),
            bytes=record.size,
        )


__all__ = [
    "API_NAMESPACE",
    "ORG_READ_SHARE_DIVISOR",
    "SHARE_NAMESPACE",
    "org_read",
    "org_read_share",
]
