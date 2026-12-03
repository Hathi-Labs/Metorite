"""CAL-6b, first part (task 1680): "block the next hour" from the chat.

``my_tasks_schedule`` takes ``start="now"`` and ``minutes``. No new tool and no
new pack: the tool that the calendar day pack already holds does the work.

Mutations. M4: drop the offset check of ``end``.
``test_with_now_an_end_needs_its_offset``. M5: drop the new pack words.
``test_block_the_next_hour_loads_the_calendar_pack``. M1: ``core.py``: round down in ``_next_quarter``.
``test_now_rounds_up_to_a_quarter_hour``. M2: use 30 for each block.
``test_block_the_next_hour``. M3: drop the ``end`` and ``minutes`` refusal.
``test_a_bad_length_writes_nothing``.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

pytest.importorskip("skill_my_tasks")

from skill_my_tasks import core

TID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def writes(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    seen: list[dict] = []

    async def patch(item_id: str, body: dict) -> None:
        seen.append(body)

    async def task(item_id: str) -> dict:
        return {"id": item_id}

    async def show(item: dict) -> str:
        return "the task"

    monkeypatch.setattr(core, "_patch_personal", patch)
    monkeypatch.setattr(core, "_my_task", task)
    monkeypatch.setattr(core, "_show", show)
    return seen


@pytest.mark.parametrize(("now", "want"), [
    ((10, 0, 0), (10, 0)), ((10, 0, 1), (10, 15)), ((10, 14, 59), (10, 15)),
    ((10, 46, 0), (11, 0)),
])
def test_now_rounds_up_to_a_quarter_hour(now, want) -> None:
    got = core._next_quarter(datetime(2026, 12, 3, *now, tzinfo=UTC))
    assert got == datetime(2026, 12, 3, *want, tzinfo=UTC)


def test_the_quarter_hour_holds_in_a_zone_of_45_minutes() -> None:
    kathmandu = timezone(timedelta(hours=5, minutes=45))
    got = core._next_quarter(datetime(2026, 12, 3, 10, 7, tzinfo=kathmandu))
    assert got.astimezone(kathmandu).strftime("%H:%M") == "10:15"


@pytest.mark.asyncio
async def test_block_the_next_hour(writes, monkeypatch) -> None:
    first = datetime(2026, 12, 3, 10, 15, tzinfo=UTC)
    monkeypatch.setattr(core, "_next_quarter", lambda _now: first)
    said = await core.my_tasks_schedule(TID, "Now", minutes=60)
    assert writes == [{"scheduled_start": first.isoformat(),
                       "scheduled_end": (first + timedelta(hours=1)).isoformat()}]
    assert "2026-12-03T10:15:00+00:00" in said and "(UTC)" in said


@pytest.mark.asyncio
async def test_minutes_work_with_a_given_start_and_30_is_the_default(writes) -> None:
    start = "2026-12-03T14:00:00+05:30"
    await core.my_tasks_schedule(TID, start, minutes=90)
    await core.my_tasks_schedule(TID, start)
    assert [w["scheduled_end"] for w in writes] == [
        "2026-12-03T15:30:00+05:30", "2026-12-03T14:30:00+05:30"]
    assert {w["scheduled_start"] for w in writes} == {start}


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"minutes": 4}, {"minutes": 1441}, {"minutes": -30},
    {"minutes": 60, "end": "2026-12-03T15:00:00+05:30"},
])
async def test_a_bad_length_writes_nothing(writes, kwargs) -> None:
    said = await core.my_tasks_schedule(TID, "now", **kwargs)
    assert writes == [] and "I scheduled nothing" in said


@pytest.mark.asyncio
async def test_with_now_an_end_needs_its_offset(writes, monkeypatch) -> None:
    first = datetime(2026, 12, 3, 10, 15, tzinfo=UTC)
    monkeypatch.setattr(core, "_next_quarter", lambda _now: first)
    for bad in ("2026-12-03T17:00:00", "2026-12-03T10:00:00+00:00", "five"):
        assert "I scheduled nothing" in await core.my_tasks_schedule(TID, "now", end=bad)
    assert writes == []
    said = await core.my_tasks_schedule(TID, "now", end="2026-12-03T17:00:00+05:30")
    assert writes[0]["scheduled_end"] == "2026-12-03T11:30:00+00:00"
    assert "10:15:00+00:00 to 2026-12-03T11:30:00+00:00 (UTC)" in said


@pytest.mark.parametrize("said", [
    "block the next hour", "Block the next hour for the report",
    "block the next 2 hours for the deck",
])
def test_block_the_next_hour_loads_the_calendar_pack(said) -> None:
    from acb_skills import tool_packs as tp

    from tests.unit.test_tool_packs_choice import EVERY, _turn

    choice = tp.choose(_turn(words=said), allowed=EVERY, base_tools=55)
    assert "calendar-day" in choice.slugs, (said, choice)
