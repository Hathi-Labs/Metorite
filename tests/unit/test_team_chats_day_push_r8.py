"""TC-9d, R8: the morning push of the WhatsApp groups, counts only (task 6328).

Spec: ``project-docs/specs/team_chats.md`` §7.13.5, D-TCH-13.

The reminder loop, ``reach/groups_push.py`` and the push channel run on a
promoted scratch database, as the app role under FORCE RLS. The world is the one
of ``test_due_push_r8.py``: two orgs, a frozen ``now``, the real sender and a
fake push service. In org B, Asha reads groups, Nima reads none and is on no
list, and Wendy lives in Los Angeles. Carl is in org A.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_day_push_r8.py -v -rs

**The mutations (R7).** Each turned the named test red.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``day_counts.read`` reads each channel of the org | ``test_r8_the_counts_are_the_ones_of_the_groups_of_the_member`` |
| M2 | ``day_counts.read`` drops the marks | ``test_r8_the_counts_are_the_ones_of_the_groups_of_the_member`` |
| M3 | ``groups_push._yesterday`` takes a UTC day | ``test_r8_yesterday_is_the_day_of_the_member`` |
| M4 | ``groups_push.read_facts`` does not ask the flag | ``test_r8_a_change_after_the_plan_stops_the_push`` |
| M5 | ``groups_push.read_facts`` does not read the counts again | ``test_r8_a_change_after_the_plan_stops_the_push`` |
| M6 | ``team_chats_day_push_allowed`` does not ask ``team_chats_allowed`` | ``test_r8_each_switch_closes_the_plan`` |
| M7 | ``_plan_one`` checks ``feature:projects`` for the groups | ``test_r8_the_counts_are_the_ones_of_the_groups_of_the_member`` |
| M8 | the marks have one key for both kinds | ``test_r8_the_two_pushes_stay_apart`` |
| M9 | the org leaves the tag or the link | ``test_r8_the_push_holds_counts_and_nothing_else`` |
| M10 | ``_next_start`` has one key for both kinds | ``test_each_push_keeps_its_own_turn`` |
| M11 | a groups row sorts with the due rows | ``test_r8_a_due_push_goes_before_the_groups`` |
| M12 | the counts have no time limit | ``test_r8_a_slow_count_holds_nothing`` |

It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.reach import due_push, groups_push, outbox
from gateway.reminders import loop
from gateway.team_channels import day_counts, store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import _exec_file
from tests.unit.test_due_push_r8 import (  # noqa: F401 (fixtures)
    IST,
    LA,
    _due,
    _in_org,
    _org_name,
    _pushes,
    _rows,
    _ticks,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

SECRET = "the secret price is 42 lakh"
_INFRA = Path(__file__).resolve().parents[2] / "infra" / "postgres"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_day_push_r8.py" in r8_lists.must_run()


def _today(zone: ZoneInfo = IST) -> datetime:
    """Midnight of the last Wednesday before today. The reads take a message of
    the last 30 days of the real clock, so the day is near, and it is a working
    day with a working day before it."""
    now = datetime.now(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    return now - timedelta(days=(now.weekday() - 2) % 7 or 7)


def _seed(w: Any, org: str, sql: str, **params: Any) -> Any:
    with w.p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        got = c.execute(text(sql), {"o": org, **params})
        return got.scalar() if got.returns_rows else None


@pytest.fixture
def groups(world, monkeypatch):  # noqa: F811
    """The world with Team chats and the push open for every org."""
    s = get_settings()
    for key, value in (("team_chats_orgs", "*"), ("team_chats_off_orgs", ""),
                       ("team_chats_day_push_orgs", "*")):
        monkeypatch.setattr(s, key, value)
    yield world
    for org in (world.p.org_a, world.p.org_b):
        _seed(world, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")


def _group(w: Any, org: str, title: str, *readers: str) -> str:
    chat = _seed(w, org, "INSERT INTO team_channels (kind, provider_id, title, created_by) "
                         "VALUES ('whatsapp_group', :p, :t, 'boss@rx5.test') RETURNING id::text",
                 p=f"history:{uuid.uuid4()}", t=title)
    for who in readers:
        _seed(w, org, "INSERT INTO team_channel_readers (channel_id, user_id, added_by) "
                      "SELECT CAST(:c AS uuid), id, 'boss@rx5.test' FROM app_user "
                      "WHERE email = :e", c=chat, e=who)
    return chat


def _say(w: Any, org: str, chat: str, at: datetime, *points: tuple[str, bool, str]) -> list[str]:
    """One message, with the insights *points*: the kind, sure, and the state."""
    message = _seed(w, org, "INSERT INTO team_channel_messages (channel_id, source, source_key, "
                            "sent_at, kind, sender_label, body) VALUES (CAST(:c AS uuid), 'trial', "
                            ":k, :at, 'text', 'Ravi Kumar', :b) RETURNING id::text",
                    c=chat, k=uuid.uuid4().hex, at=at, b=f"{SECRET} {uuid.uuid4().hex}")
    return [_seed(w, org, "INSERT INTO team_channel_insights (channel_id, message_id, kind, label, "
                          "sure, state) VALUES (CAST(:c AS uuid), CAST(:m AS uuid), :k, "
                          "'Ravi sends the secret price', :s, :st) RETURNING id::text",
                  c=chat, m=message, k=kind, s=sure, st=state) for kind, sure, state in points]


def _mark(w: Any, org: str, insight: str, who: str, state: str = "not_needed") -> None:
    _seed(w, org, "INSERT INTO team_channel_insight_marks (insight_id, user_id, state) "
                  "SELECT CAST(:i AS uuid), id, :s FROM app_user WHERE email = :e",
          i=insight, s=state, e=who)


def _plan(w: Any, org: str, at: datetime) -> Any:
    return _in_org(w, org, lambda: groups_push.plan_org(org, at))


# ── The migration ──────────────────────────────────────────────────────────


def _the_migration() -> Path:
    found = [f for f in _INFRA.glob("[0-9]*_*.sql")
             if "reach_outbox_kind_known" in (body := f.read_text(encoding="utf-8"))
             and "'groups_summary'" in body]
    assert len(found) == 1, found
    return found[0]


def test_r8_the_check_takes_the_new_kind_and_keeps_the_old(promoted) -> None:  # noqa: F811
    p = promoted
    put = text("INSERT INTO reach_outbox (organization_id, member_email, channel, kind, "
               "dedupe_key, body) VALUES (CAST(:o AS uuid), 'mig@rx5.test', 'web_push', :k, "
               ":key, 'x')")
    check = text("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                 "WHERE conrelid = 'reach_outbox'::regclass AND conname = 'reach_outbox_kind_known'")
    with p.admin_engine.begin() as c:
        before = c.execute(check).scalar()
        _exec_file(c, str(_the_migration()))
    with p.admin_engine.begin() as c:
        assert c.execute(check).scalar() == before
        for kind in ("groups_summary", "due_summary", "reminder_due", "reminder_check",
                     "reminder_unconfirmed", "brief", "interrupt", "request"):
            c.execute(put, {"o": p.org_a, "k": kind, "key": f"mig-{uuid.uuid4()}"})
        c.execute(text("DELETE FROM reach_outbox WHERE member_email = 'mig@rx5.test'"))
    with pytest.raises(DBAPIError, match="reach_outbox_kind_known"), p.admin_engine.begin() as c:
        c.execute(put, {"o": p.org_a, "k": "groups", "key": f"mig-{uuid.uuid4()}"})


# ── The push ───────────────────────────────────────────────────────────────


def _asha_day(w: Any) -> tuple[datetime, str]:
    """Asha reads two groups with 3 messages, and a third one that was quiet.
    Wendy reads a group that Asha may not read, and org A has a group too."""
    b, day = w.p.org_b, _today()
    past = day - timedelta(hours=10)  # 14:00 of yesterday
    sales = _group(w, b, "Pune sales", w.asha)
    _say(w, b, sales, past, ("promise", True, "open"), ("question", False, "open"))
    marks = _say(w, b, sales, past, ("problem", True, "open"), ("promise", True, "closed"),
                 ("decision", True, "open"), ("question", True, "open"))
    _mark(w, b, marks[0], w.asha)
    _mark(w, b, marks[3], w.nima)  # the mark of another member hides nothing
    depot = _group(w, b, "Nashik depot", w.asha)
    _say(w, b, depot, day - timedelta(minutes=1))
    _say(w, b, depot, day + timedelta(minutes=1), ("problem", True, "open"))  # today
    _say(w, b, depot, day - timedelta(hours=25), ("problem", True, "open"))  # the day before
    _group(w, b, "Quiet", w.asha)
    _say(w, b, _group(w, b, "Board only", w.wendy), past, ("problem", True, "open"))
    _say(w, w.p.org_a, _group(w, w.p.org_a, "Other org", w.carl), past)
    return day, sales


def test_r8_the_counts_are_the_ones_of_the_groups_of_the_member(groups) -> None:
    w = groups
    day, _ = _asha_day(w)
    out = _ticks(w, day + timedelta(hours=7, minutes=59), day + timedelta(hours=8))
    assert w.p.org_b not in out[0] or "groups_planned" not in out[0][w.p.org_b]
    assert out[1][w.p.org_b]["groups_planned"] == 1
    assert _pushes(w, w.asha)[0]["body"] == (
        f"3 messages in 2 groups, 2 open points · {_org_name(w, w.p.org_b)}")
    assert _pushes(w, w.carl)[0]["body"] == f"1 message in 1 group · {_org_name(w, w.p.org_a)}"
    # On no list: no row, no push, and no read of the feature.
    assert _rows(w, w.nima) == [] and _pushes(w, w.nima) == []
    assert "feature:chat" in w.features
    # A second tick of the morning sends nothing more.
    _ticks(w, day + timedelta(hours=8, minutes=1))
    assert len(_rows(w, w.asha)) == len(_pushes(w, w.asha)) == 1


def test_r8_the_push_holds_counts_and_nothing_else(groups) -> None:
    w = groups
    day, sales = _asha_day(w)
    _ticks(w, day + timedelta(hours=8))
    row, push = _rows(w, w.asha)[0], _pushes(w, w.asha)[0]
    assert (row.channel, row.kind, row.state, row.body) == (
        "web_push", "groups_summary", "sent", "groups_summary")
    assert not row.signal_ids and row.local_date == day.date()
    assert push["url"] == f"/team-chats?brief=yesterday&org={w.p.org_b}"
    assert push["tag"] == f"groups-summary-{w.p.org_b}"
    shown = f"{push} {row}"
    for word in ("secret", "Ravi", "Pune", "Nashik", sales, "feature"):
        assert word not in shown, word
    assert set(push) <= {"title", "body", "url", "tag", "renotify"}


def test_r8_yesterday_is_the_day_of_the_member(groups) -> None:
    """Wendy lives in Los Angeles. Her day starts at 09:00."""
    w, b = groups, groups.p.org_b
    day = _today(LA)
    chat = _group(w, b, "West", w.wendy)
    _say(w, b, chat, day - timedelta(hours=1))   # 23:00 of yesterday
    _say(w, b, chat, day - timedelta(hours=23))  # 01:00 of yesterday
    _say(w, b, chat, day + timedelta(hours=1))   # 01:00 of today
    _ticks(w, day + timedelta(hours=9))
    assert _pushes(w, w.wendy)[0]["body"].startswith("2 messages in 1 group ·")


def test_r8_no_message_is_no_push_and_a_day_off_is_quiet(groups) -> None:
    w, b, day = groups, groups.p.org_b, _today()
    chat = _group(w, b, "Pune sales", w.asha)
    assert _plan(w, b, day + timedelta(hours=8)) == {"groups_nothing": 1}
    # The mark of the empty read: a message that comes in late starts no push.
    _say(w, b, chat, day - timedelta(hours=2))
    assert _plan(w, b, day + timedelta(hours=8, minutes=1)) == {}
    sunday = day - timedelta(days=3)
    _say(w, b, chat, sunday - timedelta(hours=2))
    assert _plan(w, b, sunday + timedelta(hours=8)) == {"groups_day_off": 1}
    # An outage of the whole morning sends no late push.
    assert _plan(w, b, day - timedelta(days=1) + timedelta(hours=12, minutes=1)) == {}
    assert _rows(w, w.asha) == []


@pytest.mark.parametrize("setting,value", [
    ("team_chats_day_push_orgs", ""), ("team_chats_orgs", ""), ("team_chats_off_orgs", "B"),
    ("web_push_enabled", False)])
def test_r8_each_switch_closes_the_plan(groups, monkeypatch, setting, value) -> None:
    w = groups
    day, _ = _asha_day(w)
    monkeypatch.setattr(get_settings(), setting, w.p.org_b if value == "B" else value)
    assert _plan(w, w.p.org_b, day + timedelta(hours=8)) == {}
    assert _rows(w, w.asha) == []


@pytest.mark.parametrize("change,reason", [
    ("off list", "flag_off"), ("no reader", "gone"), ("no message", "nothing_due"),
    ("late", "expired")])
def test_r8_a_change_after_the_plan_stops_the_push(groups, monkeypatch, change, reason) -> None:
    w, b = groups, groups.p.org_b
    day, _ = _asha_day(w)
    at = day + timedelta(hours=8)
    assert _plan(w, b, at) == {"groups_planned": 1}
    if change == "off list":
        monkeypatch.setattr(get_settings(), "team_chats_off_orgs", b)
    elif change == "no reader":
        _seed(w, b, "DELETE FROM team_channel_readers WHERE organization_id = CAST(:o AS uuid)")
    elif change == "no message":
        _seed(w, b, "DELETE FROM team_channel_messages WHERE organization_id = CAST(:o AS uuid)")
    else:
        at = day + timedelta(hours=12, minutes=1)
    _ticks(w, at)
    assert [(r.state, r.reason) for r in _rows(w, w.asha)] == [("skipped", reason)]
    assert _pushes(w, w.asha) == []


def test_r8_a_member_with_no_chat_gets_no_push(groups) -> None:
    w = groups
    day, _ = _asha_day(w)
    w.refused.add(w.asha)
    assert _plan(w, w.p.org_b, day + timedelta(hours=8)) == {"groups_no_feature": 1}
    assert _rows(w, w.asha) == []


def test_r8_the_two_pushes_stay_apart(groups) -> None:
    """A due task and a group: two rows and two pushes, with two marks."""
    w, b = groups, groups.p.org_b
    day, _ = _asha_day(w)
    at = day + timedelta(hours=8)
    # Nothing is due yet, so the plan of the tasks leaves its mark.
    assert _in_org(w, b, lambda: due_push.plan_org(b, at))["due_nothing"] == 3
    assert _plan(w, b, at) == {"groups_planned": 1}
    _due(w, w.nima, "File the GST return", day + timedelta(hours=12))
    w.redis.values.clear()
    _ticks(w, at + timedelta(minutes=1))
    assert [r.kind for r in _rows(w, w.asha)] == ["groups_summary"]
    assert [r.kind for r in _rows(w, w.nima)] == ["due_summary"]
    assert [p["title"] for p in _pushes(w, w.nima)] == ["1 due today"]


def test_each_push_keeps_its_own_turn(monkeypatch) -> None:
    monkeypatch.setattr(due_push, "_next_start", {})
    today = _today().date()

    def take(kind: str) -> str:
        slots = [due_push.Slot(m, today, kind) for m in ("a", "b", "c")]
        return due_push._take("org", slots, 1)[0].member

    assert [take(k) for k in (due_push.KIND, groups_push.KIND, due_push.KIND,
                              groups_push.KIND)] == ["a", "a", "b", "b"]


def test_the_due_tasks_of_every_org_plan_first(monkeypatch) -> None:
    """The counts of the groups cost time, and the plan has one deadline for all
    orgs. So no org waits for the groups of another one with its due tasks."""
    orgs = [str(uuid.uuid4()) for _ in range(3)]
    seen: list[tuple[str, str]] = []

    def record(kind: str) -> Any:
        async def plan_org(org: str, *_: Any) -> dict[str, int]:
            seen.append((kind, org))
            return {}
        return plan_org

    monkeypatch.setattr(due_push, "plan_org", record("due"))
    monkeypatch.setattr(groups_push, "plan_org", record("groups"))
    monkeypatch.setattr(loop, "_stopping", asyncio.Event())
    asyncio.run(loop._plan_phase(orgs, None, {}))
    assert [kind for kind, _ in seen] == ["due"] * 3 + ["groups"] * 3
    assert {o for k, o in seen if k == "due"} == {o for k, o in seen if k == "groups"} == set(orgs)


def test_r8_a_due_push_goes_before_the_groups(groups) -> None:
    w, b = groups, groups.p.org_b
    for who, kind in (("aaa", "groups_summary"), ("mmm", "due_summary"), ("zzz", "reminder_due")):
        _seed(w, b, "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, "
                    "dedupe_key, body) VALUES (CAST(:o AS uuid), :m, 'web_push', :k, :key, 'x')",
              m=f"{who}@rx5.test", k=kind, key=f"{kind}:{who}")
    got = _in_org(w, b, lambda: outbox.planned_pushes(b, limit=10))
    assert [kind for _, kind in got] == ["reminder_due", "due_summary", "groups_summary"]


@pytest.mark.parametrize("door", ["session", "store"])
def test_r8_a_slow_count_holds_nothing(groups, monkeypatch, door) -> None:
    """The database cancels the count. The plan marks the day, and the claim ends
    the row, so no tick waits for the same count again."""
    w, b = groups, groups.p.org_b
    day, _ = _asha_day(w)
    at = day + timedelta(hours=8)
    real = day_counts._read

    async def slow(db: Any, *args: Any) -> Any:
        if door == "store":  # it hides the database error in its own class
            await store._execute(db, "SELECT pg_sleep(5)", {})
        await db.execute(text("SELECT pg_sleep(5)"))
        return await real(db, *args)

    assert _plan(w, b, at) == {"groups_planned": 1}
    monkeypatch.setattr(day_counts, "TIMEOUT_MS", 50)
    monkeypatch.setattr(day_counts, "_read", slow)
    _ticks(w, at)
    assert [(r.state, r.reason) for r in _rows(w, w.asha)] == [("skipped", "too_slow")]
    _seed(w, b, "DELETE FROM reach_outbox WHERE organization_id = CAST(:o AS uuid)")
    assert _plan(w, b, at) == {"groups_nothing": 1}
    monkeypatch.setattr(day_counts, "_read", real)
    assert _plan(w, b, at) == {}, "the mark keeps the day quiet"


def test_r8_the_limit_ends_with_the_count(groups) -> None:
    w, b = groups, groups.p.org_b
    day, _ = _asha_day(w)

    async def work() -> tuple[str, str]:
        from acb_common.db import tenant_session

        async with tenant_session(b) as db:
            ask = text("SELECT current_setting('statement_timeout')")
            before = (await db.execute(ask)).scalar_one()
            await day_counts.read(db, w.asha, day - timedelta(days=1), day)
            return before, (await db.execute(ask)).scalar_one()

    before, after = _in_org(w, b, work)
    assert before == after
