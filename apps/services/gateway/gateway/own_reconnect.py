"""The member's own accounts that need a new sign-in (OB-16a, task 1357).

Owning spec: ``project-docs/specs/onboarding.md`` §12.5. The needs sources
``own_mailboxes`` and ``own_calendars`` of ``routes/shell/needs.py`` show them on
My Day and in the bell, so a dead sign-in is never silent.

* :func:`own_reconnect_on` is the one reader of ``OWN_RECONNECT_ORGS``.
* :func:`dead_calendars` is the calendar read. The mailbox read is
  ``routes.email.transport.accounts.dead_mailboxes``, beside its table.

Each read gives only the accounts of the member who asks. A row holds the
address of the account and a time. It never holds the stored error or a token.

Fences: ``tests/unit/test_own_reconnect.py`` and
``tests/unit/test_own_reconnect_r8.py`` (R8).
"""
from __future__ import annotations

from typing import Any

from acb_common import get_settings
from acb_common.db import tenant_session


def own_reconnect_on(org: object) -> bool:
    """``OWN_RECONNECT_ORGS`` holds *org*, or ``*``. No org is false."""
    name = str(org or "").strip().lower()
    if not name:
        return False
    raw = str(getattr(get_settings(), "own_reconnect_orgs", "") or "")
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return "*" in listed or name in listed


async def dead_calendars(org: str, member: str) -> list[dict[str, Any]]:
    """The calendar accounts of *member* with the status ``needs_reconnect``.

    ``at`` is the last good sync, or the time of the connect when no sync ran.
    The caller checks the two flags first."""
    from gateway.calendar_sync import connections
    from gateway.connections import store

    async with tenant_session(org) as db:
        rows = await connections.member_connections(db, org, member)
    return [{"id": c.id, "address": connections.account_address(c),
             "at": c.last_sync_at or c.created_at}
            for c in rows if c.status == store.STATUS_NEEDS_RECONNECT]
