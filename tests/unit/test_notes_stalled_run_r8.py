"""Task 6836 slice 2b: a transcription that a restart killed can start again (R8).

Spec: ``project-docs/specs/customer_console.md`` §6A.10d. A gateway restart kills
the job and leaves its run "running" for ever. The meeting then showed a spinner
with no way out.

* ``notes-run-stalled``: an active run older than ``RUN_STALLED_AFTER`` is stalled,
  and the meeting read says so.
* ``notes-retranscribe-once``: a run that can still be alive refuses a second one,
  because each run pays the vendor. A dead run closes, and one new run starts.

R8, on ``TENANT_LADDER_DATABASE_URL``. The imported ``pytestmark`` skips without it.
⚠️ Keep the name here: ``affected_tests.py --r8`` reads the text of this file.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway.routes.notes import events, meetings, recordings
from gateway.routes.notes.core import RUN_STALLED_AFTER, run_is_stalled
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists

# ``promoted`` and ``world`` are fixtures used by name.
from tests.unit.test_notes_jobs_bound_r8 import (  # noqa: F401
    OWNER_B,
    _app_role,
    _state,
    promoted,
    pytestmark,
    world,
)

DEAD = RUN_STALLED_AFTER + timedelta(minutes=5)


@pytest.fixture
def spawned(monkeypatch):
    """The jobs that the route started. None of them runs."""
    jobs: list[Any] = []
    monkeypatch.setattr(recordings, "_spawn_pipeline", jobs.append)
    yield jobs
    for job in jobs:
        job.close()


def _age(world: Any, age: timedelta, status: str = "running") -> None:  # noqa: F811
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE summary_run SET status = :s, created_at = :t "
                       "WHERE id = CAST(:r AS uuid)"),
                  {"s": status, "t": datetime.now(UTC) - age, "r": world.b["run"]})


async def _bound(world: Any, call: Any) -> Any:  # noqa: F811
    async with _app_role(world):
        token = bind_tenant(world.org_b)
        try:
            return await call()
        finally:
            release_tenant(token)


def _user(world: Any) -> UserContext:  # noqa: F811
    return UserContext(email=OWNER_B, role=UserRole.EMPLOYEE, access=build_access([]),
                       organization_id=world.org_b)


async def _again(world: Any) -> Any:  # noqa: F811
    return await recordings.retranscribe(world.b["meeting"], user=_user(world))


def _runs(world: Any) -> list[tuple[str, str | None]]:  # noqa: F811
    return [(r["status"], r["error"]) for r in _state(world, world.b["meeting"])["runs"]]


@pytest.mark.parametrize("status", ["queued", "running"])
async def test_a_live_run_refuses_a_second_one(world, spawned, status):  # noqa: F811
    _age(world, RUN_STALLED_AFTER - timedelta(minutes=5), status)
    with pytest.raises(HTTPException) as refused:
        await _bound(world, lambda: _again(world))
    assert refused.value.status_code == 409 and spawned == []
    assert _runs(world) == [(status, None)]


async def test_a_dead_run_closes_and_one_new_run_starts(world, spawned):  # noqa: F811
    _age(world, DEAD)
    got = await _bound(world, lambda: _again(world))
    assert len(spawned) == 1 and got["run_id"] != world.b["run"]
    assert _runs(world) == [("failed", "The server restarted during this run."), ("queued", None)]
    assert _state(world, world.b["meeting"])["meeting"][0]["status"] == "processing"


async def test_two_clicks_at_once_make_one_run(world, spawned):  # noqa: F811
    _age(world, timedelta(0), "failed")

    async def both() -> list[Any]:
        return await asyncio.gather(_again(world), _again(world), return_exceptions=True)

    got = await _bound(world, both)
    refused = [g for g in got if isinstance(g, HTTPException)]
    assert [r.status_code for r in refused] == [409] and len(spawned) == 1
    assert [s for s, _ in _runs(world)] == ["failed", "queued"]


async def test_a_failed_meeting_starts_a_new_run(world, spawned):  # noqa: F811
    _age(world, timedelta(0), "failed")
    await _bound(world, lambda: _again(world))
    assert len(spawned) == 1


@pytest.mark.parametrize(("age", "stalled"), [(DEAD, True), (timedelta(minutes=30), False)])
async def test_the_page_and_the_stream_name_a_dead_run(world, age, stalled):  # noqa: F811
    _age(world, age)
    mid = world.b["meeting"]
    page = await _bound(world, lambda: meetings.get_meeting(mid, user=_user(world)))
    snap = await _bound(world, lambda: events._snapshot(mid))
    assert [r.stalled for r in page.runs] == [stalled]
    assert [r["stalled"] for r in snap["runs"]] == [stalled]


def _finish(world: Any, ago: timedelta, segments: int = 2) -> None:  # noqa: F811
    """The state right after a transcription, before its notes start."""
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE summary_run SET status = 'done', finished_at = :t, "
                       "result = CAST(:j AS jsonb) WHERE id = CAST(:r AS uuid)"),
                  {"t": datetime.now(UTC) - ago, "j": f'{{"segments": {segments}}}',
                   "r": world.b["run"]})
        c.execute(text("UPDATE meeting SET status = 'ready', summary_md = 'old notes' "
                       "WHERE id = CAST(:m AS uuid)"), {"m": world.b["meeting"]})


@pytest.mark.parametrize(("ago", "segments", "due"), [
    (timedelta(seconds=20), 2, True), (timedelta(minutes=10), 2, False), (timedelta(seconds=20), 0, False),
])
async def test_the_stream_stays_open_until_the_notes_start(
    world, ago, segments, due,  # noqa: F811
):
    """A page that stops reading in this gap offers a second paid notes run."""
    _finish(world, ago, segments)
    mid = world.b["meeting"]
    page = await _bound(world, lambda: meetings.get_meeting(mid, user=_user(world)))
    snap = await _bound(world, lambda: events._snapshot(mid))
    assert (page.notes_due, snap["notes_due"], events._is_terminal(snap)) == (due, due, not due)


async def test_a_dead_run_does_not_hold_the_stream_of_a_ready_meeting(world):  # noqa: F811
    _finish(world, timedelta(hours=9))
    _age(world, DEAD)
    snap = await _bound(world, lambda: events._snapshot(world.b["meeting"]))
    assert events._is_terminal(snap)


async def test_an_abandoned_recording_does_not_win(world, spawned):  # noqa: F811
    """A reload in the middle of a recording leaves a row with no size. It loses even
    as the newest row. Of two real recordings, the newest wins."""
    _age(world, timedelta(0), "failed")
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE meeting_recording SET channel = 'mic' WHERE id = CAST(:r AS uuid)"),
                  {"r": world.b["recording"]})
        for age, size in (("-1 minute", 0), ("2 hours", 10)):
            c.execute(text(
                "INSERT INTO meeting_recording (meeting_id, organization_id, channel, "
                "artifact_path, mime, byte_size, created_at) VALUES (CAST(:m AS uuid), "
                "CAST(:o AS uuid), 'mic', 'x.webm', 'audio/webm', :s, now() - CAST(:a AS interval))"),
                {"m": world.b["meeting"], "o": world.org_b, "s": size, "a": age})
    got = await _bound(world, lambda: _again(world))
    assert got["recording_id"] == world.b["recording"]


def test_only_an_active_run_is_stalled():
    old = datetime.now(UTC) - DEAD
    assert run_is_stalled("running", old) and run_is_stalled("queued", old)
    assert not any(run_is_stalled(s, old) for s in ("done", "failed", "cancelled"))
    assert not run_is_stalled("running", None)


def test_this_suite_is_in_the_must_run_list():
    assert "tests/unit/test_notes_stalled_run_r8.py" in r8_lists.must_run()
