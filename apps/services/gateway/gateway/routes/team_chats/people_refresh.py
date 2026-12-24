"""Ask WhatsApp who is in one linked group, and keep the answer (FO-77).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b part 2.
The link of a group and a route of an admin call it.

No database session is open while the gateway waits for the link service.

Fence: ``tests/unit/test_team_channel_unmatched_r8.py``.
"""

from __future__ import annotations

import contextlib
from typing import Any

from acb_common import get_logger
from gateway.db import tenant_session
from gateway.team_channels import people
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

_log = get_logger("gateway.team_chats.people_refresh")


async def refresh(channel_id: Any) -> bool | None:
    """Refresh the people of the linked group, for the org that the caller
    bound. True when they are known now. None when the flag leaves the org out,
    or when the channel has no open link.

    A caller that posts goes on for True ONLY. After a fault of the store the
    old list stays, and the audience still reads it as known."""
    async with tenant_session() as db:
        asked = await people.ask(db, channel_id)
    if asked is None:
        return None
    group, at = asked
    found = await people.heard(group)
    try:
        async with tenant_session() as db:
            # A keep takes a turn of the whole org, so it never waits long for one group.
            await db.execute(text("SET LOCAL lock_timeout = '5s'"))
            return await people.keep(db, channel_id, at, found)
    except DBAPIError as exc:
        _log.warning("team_chats.people_not_kept", channel_id=str(channel_id),
                     error=type(exc).__name__)
    # The list came and nobody kept it. So the people are unknown.
    with contextlib.suppress(DBAPIError):
        async with tenant_session() as db:
            await db.execute(text("SET LOCAL lock_timeout = '5s'"))
            await people.failed(db, channel_id, at)
    return False
