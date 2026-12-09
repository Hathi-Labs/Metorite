"""WS-CAL CE-10g: a synced event is its owner's alone (R8).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1a point 9, task 5841.

A Google or Outlook copy (``kind = 'external'``) may be a private event. Only
its owner sees it. The attendee arm of ``_visible_ids`` never matches it, even
when a seat names another member.

**The mutation (R7).** ``entries.py``: drop ``AND e.kind <> 'external'`` from
``ATTENDEE_ARM``. Bob then reads Ana's private title.
``test_r8_a_seat_on_a_synced_copy_shows_nothing_to_another_member``.
"""

# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text  # noqa: E402

from tests.unit.test_calendar_sync_read import (  # noqa: E402, F401
    ANA,
    BOB,
    _connect,
    _scope,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402, F401
    _DB_GATE,
    app_engine,
    promoted,
)

START = datetime(2026, 11, 18, 10, tzinfo=UTC)


async def _read(w, me: str) -> list[dict]:
    from acb_common.db import tenant_session
    from gateway.routes.tasks.entries import read_my_entries

    async with _scope(w), tenant_session(w.org) as db:
        return await read_my_entries(db, me, START - timedelta(days=1),
                                     START + timedelta(days=1), invites=True)


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_seat_on_a_synced_copy_shows_nothing_to_another_member(world) -> None:
    cid = await _connect(world, ANA)
    with world.p.admin_engine.begin() as c:
        entry = c.execute(text(
            "INSERT INTO calendar_entries (organization_id, owner_email, kind, title, "
            "starts_at, ends_at, source, connection_id, external_id) VALUES "
            "(CAST(:o AS uuid), :m, 'external', 'Doctor (private)', :s, :e, 'google', "
            "CAST(:c AS uuid), 'priv-1') RETURNING id"),
            {"o": world.org, "m": ANA, "s": START, "e": START + timedelta(hours=1),
             "c": cid}).scalar_one()
        # A seat that names Bob: no code writes one today. The rule must hold anyway.
        for who in (ANA, BOB):
            c.execute(text(
                "INSERT INTO calendar_entry_attendees (organization_id, entry_id, "
                "member_email, role, rsvp) VALUES (CAST(:o AS uuid), :i, :m, 'attendee', "
                "'accepted')"), {"o": world.org, "i": entry, "m": who})
    assert [r["title"] for r in await _read(world, ANA)] == ["Doctor (private)"]
    assert await _read(world, BOB) == []
