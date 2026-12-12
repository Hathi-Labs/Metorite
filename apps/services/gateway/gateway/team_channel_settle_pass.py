"""One settle pass of the team channel acts of one org (FO-43c-2b, task 6100).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 FO-43c-2
(Q-B). ``routes/workflows/scheduler.scan_channel_acts`` calls
:func:`settle_pass` for each org that ``settle.settle_allowed`` opens.

Why this module exists. The package ``gateway/team_channels/`` opens no
connection (R5, ``test_team_channel_audience.py``). The scheduler module
binds no tenant (H-328 (c), ``test_workflows_timer_scan.py``). The settle
needs both: one ``tenant_session(org)`` and the same org as the context
tenant. ``create_personal_task`` sends ``pm.task.created``, and
``triggers.dispatch_event`` reads the context tenant. So this module holds
the bind and the session, and nothing else.

The org comes from the loop of the scheduler, never from a payload, a
request or a model (R5).
"""

from __future__ import annotations

from typing import Any

from gateway.db import bind_tenant, release_tenant, tenant_session


async def settle_pass(organization_id: str) -> list[Any]:
    """Settle the parked acts of *organization_id* in one tenant session,
    with the same org bound as the context tenant. The session commits at
    the end of the pass. Returns the list of ``settle.Settled``."""
    from gateway.team_channels import settle

    org = str(organization_id or "").strip().lower()
    if not settle.settle_allowed(org):
        return []
    token = bind_tenant(org)
    try:
        async with tenant_session(org) as db:
            return await settle.settle_org(db, org)
    finally:
        release_tenant(token)
