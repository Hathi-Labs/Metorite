"""NDG-6 (task 7008), R8: a pause holds Reach, and its end sends one batch.

Spec: ``project-docs/specs/proactive_reach.md`` §19.4.

The world is ``test_interrupt_push_r8.ask``: a phase-4 promoted scratch database,
the non-privileged app role (so FORCE RLS binds), two orgs, a frozen app clock and
a fake push service that a test decrypts. ``not_before`` lives on the clock of the
database, and the frozen clock is in 2099. So :func:`_end_comes` moves the held
rows to "now", which is what the real clock does at the end of a pause.

**The mutations (R7).** Each one turns the named test red.

* M1. ``push_channel.read_facts``: drop the pause check.
  ``test_r8_a_pause_holds_and_its_end_sends_one_batch``.
* M2. ``pause.end_batch``: plan one row for each held row, or skip ``close_held``.
  The same test.
* M3. ``pause.end_batch``: drop the ``read_item`` check.
  ``test_r8_an_item_that_closed_does_not_count``.
* M4. ``pause.holds``: answer True for a reminder kind, or drop ``is_mail``.
  ``test_reach_pause.py::test_what_a_pause_holds``. A pause check on the reminder
  path of ``read_facts`` turns ``test_r8_the_members_own_reminder_still_comes`` red.
* M5. ``pause.store_pause``: drop ``move_held``.
  ``test_r8_a_resume_sends_the_batch_at_once``.
* M6. ``pause.paused_until``: drop the flag check.
  ``test_r8_with_the_flag_off_a_stored_pause_holds_nothing``.
* M7. ``prefs``: compare ``user_id = :uid`` with no ``lower``.
  ``test_r8_each_spelling_of_the_address_holds_the_pause``.
* M8. ``pause.end_batch``: drop ``lock_member`` AND take a random batch key.
  ``test_r8_two_workers_send_one_batch``. Each one alone stays green, because the
  lock and the key cover each other.
* M10. ``pause._items``: count each row as 1.
  ``test_r8_a_batch_that_a_second_pause_holds_keeps_its_count``.
* M11. ``pause._waits``: drop the ``except`` or the savepoint.
  ``test_r8_one_failed_read_stops_no_other_item``.
* M12. ``outbox._PLANNED_PUSHES_SQL``: sort a held row beside the reminders.
  ``test_r8_a_batch_waits_for_the_reminders``.
* M9. ``prefs.write``: store the patch alone.
  ``test_r8_a_pause_keeps_each_other_setting``.
* M13. ``prefs.write``: drop ``_LOCK_SPELLINGS_SQL``.
  ``test_r8_a_pause_and_a_feed_preference_do_not_deadlock``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway.reach import outbox, pause, prefs, push_channel, push_message
from gateway.routes.shell.prefs import _write as write_feed_pref
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_interrupt_push_r8 import _notify, ask  # noqa: F401
from tests.unit.test_reach_push import (  # noqa: F401
    ALICE,
    BOB,
    CAROL,
    PRIYA,
    RAVI,
    RAVI_MIXED,
    _dsn,
    _in_org,
    _org_name,
    _outbox,
    _payloads,
    _seed,
    _send,
    _ticks,
    _utc,
    world,
)

pytestmark = _DB_GATE


@pytest.fixture
def w(ask, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "reach_pause_orgs", "*")
    return ask


def _pause(w: Any, org: str, member: str, length: str | None, at: datetime) -> datetime | None:
    async def work() -> datetime | None:
        return await pause.store_pause(org, member, length, at)
    return _in_org(w, org, work)


def _stored(w: Any, org: str, member: str) -> dict[str, Any]:
    async def work() -> dict[str, Any]:
        async with tenant_session(org) as db:
            return await prefs.read(db, member)
    return _in_org(w, org, work)


def _end_comes(w: Any) -> None:
    """The clock of the database reaches the end of each pause."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE reach_outbox SET not_before = now() WHERE reason = 'paused'"))


def _states(w: Any, member: str) -> list[tuple[str, str | None]]:
    return [(r.state, r.reason) for r in _outbox(w, member.lower())]


def _ask(w: Any, member: str, at: datetime, monkeypatch: Any, times: int = 1) -> None:
    for i in range(times):
        _notify(w, w.p.org_b, w.task_b, [member], at + timedelta(minutes=i), monkeypatch)


def _read_one_bell(w: Any, member: str, limit: int = 1) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_notifications SET read_at = now() WHERE id IN (SELECT id FROM "
            "pm_notifications WHERE recipient = :m ORDER BY created_at LIMIT :n)"),
            {"m": member.lower(), "n": limit})


def test_r8_a_pause_holds_and_its_end_sends_one_batch(w, monkeypatch) -> None:
    """The DONE WHEN of the task. Two questions in a pause send no push. The
    end sends ONE push with the count, and it opens My Day of the org."""
    b = w.p.org_b
    assert _pause(w, b, ALICE, "2h", _utc(10, 10)) == _utc(10, 12)
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch, times=2)
    assert dict(_send(w, b, _utc(10, 10, 10))) == {"push_paused": 2}
    assert _payloads(w, ALICE) == []
    assert _states(w, ALICE) == [("planned", "paused")] * 2
    # Before the end, no step takes a held row, so it holds up no other push.
    assert not _send(w, b, _utc(10, 11))

    _end_comes(w)
    _send(w, b, _utc(10, 12, 1))
    [got] = _payloads(w, ALICE)
    assert got["title"] == "2 things need you"
    assert got["body"] == f"While you paused · {_org_name(w, b)}"
    assert got["url"] == f"/?org={b}"
    assert sorted(_states(w, ALICE), key=str) == [
        ("sent", None), ("skipped", "batched"), ("skipped", "batched")]
    _end_comes(w)
    assert not _send(w, b, _utc(10, 12, 2))
    assert len(_payloads(w, ALICE)) == 1


def test_r8_an_item_that_closed_does_not_count(w, monkeypatch) -> None:
    b = w.p.org_b
    _pause(w, b, ALICE, "2h", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch, times=2)
    _send(w, b, _utc(10, 10, 10))
    _read_one_bell(w, ALICE)
    _end_comes(w)
    _send(w, b, _utc(10, 12, 1))
    [got] = _payloads(w, ALICE)
    assert got["title"] == "1 thing needs you"


def test_r8_a_batch_with_nothing_left_sends_nothing(w, monkeypatch) -> None:
    b = w.p.org_b
    _pause(w, b, ALICE, "1h", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch, times=2)
    _send(w, b, _utc(10, 10, 10))
    _read_one_bell(w, ALICE, 2)
    _end_comes(w)
    _send(w, b, _utc(10, 11, 1))
    assert _payloads(w, ALICE) == []
    assert _states(w, ALICE) == [("skipped", "batched")] * 2


def test_r8_the_members_own_reminder_still_comes(w) -> None:
    _pause(w, w.p.org_b, ALICE, "2h", _utc(10, 10))
    _seed(w, ALICE, _utc(10, 10, 30))
    _ticks(w, _utc(10, 10, 31))
    [got] = _payloads(w, ALICE)
    assert "haircut" in str(got)


def test_r8_a_resume_sends_the_batch_at_once(w, monkeypatch) -> None:
    """The resume moves the held rows to now, with no help of the clock."""
    b = w.p.org_b
    _pause(w, b, ALICE, "tomorrow", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch)
    _send(w, b, _utc(10, 10, 10))
    assert _pause(w, b, ALICE, None, _utc(10, 10, 20)) is None
    assert _stored(w, b, ALICE) == {}
    _send(w, b, _utc(10, 10, 21))
    assert [p["title"] for p in _payloads(w, ALICE)] == ["1 thing needs you"]


def test_r8_a_longer_pause_holds_the_held_rows_longer(w, monkeypatch) -> None:
    """A row that comes due while a newer pause runs waits for its end."""
    b = w.p.org_b
    _pause(w, b, ALICE, "30m", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch)
    _send(w, b, _utc(10, 10, 10))
    _pause(w, b, ALICE, "2h", _utc(10, 10, 20))
    _end_comes(w)  # the old end: a race that the claim must survive
    _send(w, b, _utc(10, 10, 31))
    assert _payloads(w, ALICE) == []
    with w.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT not_before FROM reach_outbox WHERE member_email = :m"),
                         {"m": ALICE}).scalar_one() == _utc(10, 12, 20)


def test_r8_a_pause_holds_one_member_of_one_org(w, monkeypatch) -> None:
    """R5: Bob of the same org, and Carol of the other org, get their pushes.
    A pause of the same address in org A holds nothing in org B."""
    a, b = w.p.org_a, w.p.org_b
    _pause(w, b, ALICE, "2h", _utc(10, 10))
    _pause(w, a, BOB, "2h", _utc(10, 10))
    assert _stored(w, a, ALICE) == {} and _stored(w, b, BOB) == {}
    assert pause.KEY in _stored(w, a, BOB)
    _notify(w, b, w.task_b, [ALICE, BOB], _utc(10, 10, 5), monkeypatch)
    _notify(w, a, w.task_a, [CAROL], _utc(10, 10, 5), monkeypatch)
    _send(w, b, _utc(10, 10, 10))
    _send(w, a, _utc(10, 10, 10))
    assert len(_payloads(w, BOB)) == 1 and len(_payloads(w, CAROL)) == 1
    assert _payloads(w, ALICE) == []


def test_r8_with_the_flag_off_a_stored_pause_holds_nothing(w, monkeypatch) -> None:
    """A flip back ends each pause. The rows that a pause held go as one batch."""
    b = w.p.org_b
    _pause(w, b, ALICE, "2h", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch)
    _send(w, b, _utc(10, 10, 10))
    monkeypatch.setattr(get_settings(), "reach_pause_orgs", w.p.org_a)
    _ask(w, ALICE, _utc(10, 10, 30), monkeypatch)
    _send(w, b, _utc(10, 10, 31))
    assert [p["title"] for p in _payloads(w, ALICE)] == ["Ship the Acme deal"]
    _end_comes(w)
    _send(w, b, _utc(10, 12, 1))
    assert [p["title"] for p in _payloads(w, ALICE)][1:] == ["1 thing needs you"]


def test_r8_a_held_summary_alone_gives_a_push_with_no_count(w, monkeypatch) -> None:
    """The morning summary waits too. It is no item, so the push has no number."""
    b = w.p.org_b
    from gateway.reach import due_push

    async def open_day(db: Any, row: Any, now: datetime, *_) -> Any:
        return push_channel.Facts(None, message="unused")

    monkeypatch.setattr(due_push, "read_facts", open_day)
    _pause(w, b, ALICE, "1h", _utc(10, 8))

    async def plan() -> str | None:
        async with tenant_session(b) as db:
            return await outbox.plan_push(
                db, ALICE, kind=push_message.DUE_SUMMARY, signal_ids=[], key="due:x",
                body="due", local_date=_utc(10, 8).date())
    assert _in_org(w, b, plan)
    assert dict(_send(w, b, _utc(10, 8, 30))) == {"push_paused": 1}
    _end_comes(w)
    _send(w, b, _utc(10, 9, 1))
    assert [p["title"] for p in _payloads(w, ALICE)] == ["Your day is ready"]


def test_r8_the_batch_takes_the_cap_and_quiet_hours(w, monkeypatch) -> None:
    """A pause adds no second budget, and it rings nobody at night."""
    b = w.p.org_b
    _pause(w, b, ALICE, "2h", _utc(10, 20, 30))
    _ask(w, ALICE, _utc(10, 20, 35), monkeypatch)
    _send(w, b, _utc(10, 20, 40))
    _end_comes(w)
    _send(w, b, _utc(10, 22, 31))
    assert _payloads(w, ALICE) == []
    assert ("skipped", "quiet") in _states(w, ALICE)


def test_r8_two_workers_send_one_batch(w, monkeypatch) -> None:
    b = w.p.org_b
    _pause(w, b, ALICE, "1h", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch, times=3)
    _send(w, b, _utc(10, 10, 10))
    _end_comes(w)
    w.service.delay = 0.2

    async def go() -> None:
        async with tenant_engine_scope(_dsn(w.p.app_url)):
            token = bind_tenant(b)
            try:
                await asyncio.gather(*(
                    push_channel.send_planned(b, lambda: _utc(10, 11, 1)) for _ in range(3)))
            finally:
                release_tenant(token)
    asyncio.run(go())
    assert [p["title"] for p in _payloads(w, ALICE)] == ["3 things need you"]


def test_r8_a_batch_that_a_second_pause_holds_keeps_its_count(w, monkeypatch) -> None:
    """The send of a batch failed, and the member paused again before the retry."""
    b = w.p.org_b
    _pause(w, b, ALICE, "1h", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch, times=2)
    _send(w, b, _utc(10, 10, 10))
    _end_comes(w)
    held = [r.id for r in _outbox(w, ALICE.lower())]

    async def end() -> str | None:
        return await pause.end_batch(b, held[0], _utc(10, 11, 1))
    assert _in_org(w, b, end)
    _pause(w, b, ALICE, "1h", _utc(10, 11, 2))
    assert dict(_send(w, b, _utc(10, 11, 3))) == {"push_paused": 1}
    _end_comes(w)
    _send(w, b, _utc(10, 12, 3))
    assert [p["title"] for p in _payloads(w, ALICE)] == ["2 things need you"]


def test_r8_one_failed_read_stops_no_other_item(w, monkeypatch) -> None:
    """A read that fails in SQL breaks its savepoint only. The item still
    counts, because nothing says that it closed."""
    b = w.p.org_b
    _pause(w, b, ALICE, "1h", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch, times=2)
    _send(w, b, _utc(10, 10, 10))
    _end_comes(w)
    real, first = push_channel.read_item, _outbox(w, ALICE.lower())[0].id

    async def read_item(db: Any, row: Any, now: datetime, *_) -> Any:
        if row.id == first:
            await db.execute(text("SELECT 1 / 0"))
        return await real(db, row, now)

    monkeypatch.setattr(push_channel, "read_item", read_item)
    _send(w, b, _utc(10, 11, 1))
    assert [p["title"] for p in _payloads(w, ALICE)] == ["2 things need you"]


def test_r8_a_batch_waits_for_the_reminders(w, monkeypatch) -> None:
    """Bob's reminder goes before Alice's batch, and past the share of the
    summaries the batch waits for the next tick (RX-5)."""
    b = w.p.org_b
    _pause(w, b, ALICE, "1h", _utc(10, 10))
    _ask(w, ALICE, _utc(10, 10, 5), monkeypatch)
    _send(w, b, _utc(10, 10, 10))
    _end_comes(w)
    _notify(w, b, w.task_b, [BOB], _utc(10, 11), monkeypatch)

    async def rows() -> list[Any]:
        return await outbox.planned_pushes(b, limit=10)
    assert [kind for _, kind in _in_org(w, b, rows)] == ["interrupt", "paused"]

    async def late() -> Any:
        return await push_channel.send_planned(b, lambda: _utc(10, 11, 1),
                                               summaries_over=lambda: True)
    _in_org(w, b, late)
    assert len(_payloads(w, BOB)) == 1 and _payloads(w, ALICE) == []


def test_r8_each_spelling_of_the_address_holds_the_pause(w) -> None:
    """The session writes the mixed case and the loops read the lower case."""
    b = w.p.org_b
    with w.p.admin_engine.begin() as c:
        c.execute(text("INSERT INTO user_settings (organization_id, user_id, timezone) "
                       "VALUES (CAST(:o AS uuid), :u, 'UTC')"), {"o": b, "u": RAVI})
    _pause(w, b, RAVI_MIXED, "1h", _utc(10, 10))
    # No second row: it would hold the default zone, and move the member's day.
    with w.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM user_settings WHERE lower(user_id) = "
                              "lower(:u)"), {"u": RAVI}).scalar_one() == 1
    assert _stored(w, b, RAVI) == _stored(w, b, RAVI_MIXED) != {}
    _pause(w, b, RAVI, None, _utc(10, 10, 5))
    assert _stored(w, b, RAVI_MIXED) == {}


def test_r8_a_pause_and_a_feed_preference_do_not_deadlock(w) -> None:
    """Both writers change each spelling row of one member (task 7285). The table
    holds the rows against the lock order, so an UPDATE with no lock takes them the
    wrong way. The feed writer holds the first row when the pause begins. Without the
    ordered lock, Postgres then stops one of the two."""
    b = w.p.org_b
    with w.p.admin_engine.begin() as c:
        first, second = c.execute(text(
            "SELECT u FROM unnest(CAST(:us AS text[])) AS t(u) ORDER BY u"),
            {"us": [RAVI, RAVI_MIXED]}).scalars().all()
        for user in (second, first):
            c.execute(text("INSERT INTO user_settings (organization_id, user_id, timezone) "
                           "VALUES (CAST(:o AS uuid), :u, 'UTC')"), {"o": b, "u": user})

    async def waits() -> None:
        """Until the pause waits for a row lock of the feed writer."""
        for _ in range(200):
            with w.p.admin_engine.connect() as c:
                if c.execute(text(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                        "AND wait_event_type = 'Lock' AND query LIKE '%user_settings%'"
                )).scalar_one():
                    return
            await asyncio.sleep(0.05)
        raise AssertionError("the pause never waited")

    async def both() -> None:
        async with tenant_session(b) as db:
            await db.execute(text("SELECT 1 FROM user_settings WHERE user_id = :u FOR UPDATE"),
                             {"u": first})
            held = asyncio.create_task(pause.store_pause(b, RAVI_MIXED, "1h", _utc(10, 10)))
            await waits()
            await write_feed_pref(db, RAVI, "hide_push_details", True)
        assert await held == _utc(10, 11)
    _in_org(w, b, both)
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text("SELECT reach_prefs, my_day_prefs FROM user_settings WHERE "
                              "lower(user_id) = lower(:u)"), {"u": RAVI}).all()
    assert [tuple(r) for r in rows] == [
        ({pause.KEY: _utc(10, 11).isoformat()}, {"hide_push_details": True})] * 2


def test_r8_a_pause_keeps_each_other_setting(w) -> None:
    """The write changes its own key, and no other key or column. "Tomorrow"
    follows the zone of the member: 09:00 in Kolkata is 03:30 UTC."""
    b = w.p.org_b

    async def seed() -> None:
        async with tenant_session(b) as db:
            await prefs.write(db, PRIYA, {"cap": 2})
            await write_feed_pref(db, PRIYA, "open_in_app", ["email"])
    _in_org(w, b, seed)
    assert _pause(w, b, PRIYA, "tomorrow", _utc(10, 10)) == _utc(11, 3, 30)
    assert _stored(w, b, PRIYA) == {"cap": 2, pause.KEY: _utc(11, 3, 30).isoformat()}
    with w.p.admin_engine.connect() as c:
        row = c.execute(text("SELECT timezone, day_start_hour, my_day_prefs FROM user_settings "
                             "WHERE user_id = :u"), {"u": PRIYA}).one()
    assert (row.timezone, row.day_start_hour) == ("Asia/Kolkata", 8)
    assert row.my_day_prefs == {"open_in_app": ["email"]}
