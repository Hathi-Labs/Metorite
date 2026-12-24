"""Ask WhatsApp who is in one linked group, and keep the answer (FO-77).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b part 2.
The link of a group and a route of an admin call it.

No database session is open while the gateway waits for the link service.

Fence: ``tests/unit/test_team_channel_unmatched_r8.py``.
"""

from __future__ import annotations

from typing import Any

from gateway.db import tenant_session
from gateway.team_channels import people


async def refresh(channel_id: Any) -> bool | None:
    """Refresh the people of the linked group, for the org that the caller
    bound. True when they are known now. None when the flag leaves the org out,
    or when the channel has no open link."""
    async with tenant_session() as db:
        asked = await people.ask(db, channel_id)
    if asked is None:
        return None
    group, at = asked
    found = await people.heard(group)
    async with tenant_session() as db:
        return await people.keep(db, channel_id, at, found)
