"""WS-CAL CE-18 — my answer to a synced event, from the provider.

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rules 5 and 6 ·
task 3773.

The mapping tests need no database. The R8 tests run the REAL writer and the
REAL read on a phase-4 promoted scratch database, as the non-privileged app
role. No test calls Google or Microsoft.

**The mutations (R7).** M1: ``writer.py``: drop ``_ANSWER_SQL``.
``test_r8_an_accept_at_the_provider_changes_my_answer``. M2: ``writer.py``:
drop ``_NO_ANSWER_SQL``. The same test.
"""
# ruff: noqa: F811 - pytest takes the imported fixtures by name.
from __future__ import annotations

import pytest

pytest.importorskip("sqlalchemy")

from gateway.calendar_sync import google, outlook_graph
from gateway.calendar_sync.provider import RemoteEvent

from tests.unit.test_calendar_sync_read import (  # noqa: F401
    ANA,
    BOB,
    _connect,
    world,
)
from tests.unit.test_calendar_uid_match_r8 import _event, _read, _write
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

TIMES = {"start": {"dateTime": "2026-11-20T09:00:00Z"},
         "end": {"dateTime": "2026-11-20T10:00:00Z"}}


@pytest.mark.parametrize(("people", "want"), [
    (None, None),
    ([{"responseStatus": "accepted"}], None),  # another person's answer
    ([{"responseStatus": "declined"}, {"self": True, "responseStatus": "needsAction"}],
     "needs_action"),
    ([{"self": True, "responseStatus": "accepted"}], "accepted"),
    ([{"self": True, "responseStatus": "tentative"}], "tentative"),
    ([{"self": True, "responseStatus": "declined"}], "declined"),
    ([{"self": True, "responseStatus": "surprise"}], None),
])
def test_google_gives_my_answer_from_my_own_row(people, want) -> None:
    item = {"id": "g"} | TIMES | ({"attendees": people} if people else {})
    assert google.map_event(item).my_rsvp == want
    assert "attendees(self,responseStatus)" in google.EVENT_FIELDS


@pytest.mark.parametrize(("response", "want"), [
    (None, None), ("none", None), ("organizer", None), ("notResponded", "needs_action"),
    ("accepted", "accepted"), ("tentativelyAccepted", "tentative"), ("declined", "declined"),
])
def test_graph_gives_my_answer(response, want) -> None:
    event = {"id": "o", "start": {"dateTime": "2026-11-20T09:00:00", "timeZone": "UTC"},
             "end": {"dateTime": "2026-11-20T10:00:00", "timeZone": "UTC"}}
    if response:
        event["responseStatus"] = {"response": response}
    assert outlook_graph.parse_event(event).my_rsvp == want


@pytest.mark.asyncio
@_DB_GATE
@pytest.mark.parametrize("source", ["google", "outlook"])
async def test_r8_an_accept_at_the_provider_changes_my_answer(world, source) -> None:
    cid = await _connect(world, ANA)
    answers = [("needs_action", "e1"), ("accepted", "e2"), ("declined", "e3"), (None, "e4")]
    for answer, etag in answers:
        stats = await _write(world, cid, _event(my_rsvp=answer, etag=etag), source=source)
        assert stats.added + stats.updated == 1
        [seen] = await _read(world, ANA)
        assert seen["my_rsvp"] == answer
    assert await _read(world, BOB) == []
    # A delete takes the seat with the copy.
    await _write(world, cid, _event(my_rsvp="accepted", etag="e5"), source=source)
    await _write(world, cid, RemoteEvent(external_id="g-1", deleted=True), source=source)
    assert await _read(world, ANA) == []
