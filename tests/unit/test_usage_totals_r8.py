"""USG-2 (task 7035): the daily totals and their retention, on a real database (R8).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.2, §4.3 and §5.2.
The clock is 14:00 on 28 December 2026 in India (``_usage_r8.NOW``).

How to run: as ``test_usage_rls_r8.py`` says. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from acb_common.db import tenant_session
from acb_common.settings import get_settings
from acb_common.usage_keys import ACT_KEYS
from gateway import usage_totals
from gateway.jobs import worker
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit._usage_r8 import NOW, TODAY, World, at, clean
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

YESTERDAY = TODAY - timedelta(days=1)
FIRST = TODAY - timedelta(days=2)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_usage_totals_r8.py" in r8_lists.must_run()


@pytest.fixture
def w(promoted, monkeypatch):  # noqa: F811 — a fixture
    monkeypatch.setenv("USAGE_PRESENCE_ORGS", "*")
    monkeypatch.setenv("JOB_QUEUE", "1")
    monkeypatch.setattr(usage_totals, "_now", lambda: NOW)
    get_settings.cache_clear()
    world = World(promoted)
    clean(world)
    yield world
    clean(world)
    get_settings.cache_clear()


async def _compute(w: World, org: str | None = None, now: datetime = NOW) -> None:
    await w.in_org(org or w.a, lambda db: usage_totals.compute(db, now))


# ── The window ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("now", "last"), [
    (datetime(2026, 12, 27, 18, 29, tzinfo=UTC), date(2026, 12, 27)),
    (datetime(2026, 12, 27, 18, 30, tzinfo=UTC), date(2026, 12, 28)),
])
def test_the_window_is_three_india_days(now, last) -> None:
    first, end, lo, hi = usage_totals.window(now)
    assert (first, end) == (last - timedelta(days=2), last)
    assert (hi - lo) == timedelta(days=3)
    assert lo.astimezone(UTC).hour == 18 and lo.astimezone(UTC).minute == 30


# ── Minutes and visits ──────────────────────────────────────────────────────


@_DB_GATE
async def test_two_tabs_in_one_minute_give_one_minute(w) -> None:
    ana = w.person()
    w.seen(ana, "tasks", at(10, 0, second=40))
    w.seen(ana, "crm", at(10, 0, second=5))
    await _compute(w)
    # The minute goes to the module with the earliest `at`. The other keeps its visit.
    assert w.totals(ana) == [(TODAY, "crm", None, 1, 1), (TODAY, "tasks", None, 1, 0)]


@_DB_GATE
async def test_ten_minutes_of_two_tabs_give_ten_minutes(w) -> None:
    ana = w.person()
    for minute in range(10):
        w.seen(ana, "crm", at(10, minute, second=5 if minute < 7 else 30))
        w.seen(ana, "tasks", at(10, minute, second=20))
    await _compute(w)
    assert w.totals(ana) == [(TODAY, "crm", None, 1, 7), (TODAY, "tasks", None, 1, 3)]


@_DB_GATE
async def test_a_visit_starts_after_30_minutes_with_no_row(w) -> None:
    ana = w.person()
    for hour, minute in ((9, 0), (9, 30), (10, 1), (10, 2)):
        w.seen(ana, "crm", at(hour, minute))
    await _compute(w)
    # 9:30 has a row in the 30 minutes before it, and 10:01 has none.
    assert w.totals(ana) == [(TODAY, "crm", None, 2, 4)]


@_DB_GATE
async def test_a_stay_over_midnight_is_one_visit(w) -> None:
    ana = w.person()
    w.seen(ana, "crm", at(23, 59, day=YESTERDAY))
    w.seen(ana, "crm", at(0, 0))
    before = FIRST - timedelta(days=1)
    w.seen(ana, "chat", at(23, 50, day=before))
    w.seen(ana, "chat", at(0, 5, day=FIRST))
    await _compute(w)
    assert w.totals(ana) == [
        (FIRST, "chat", None, 0, 1), (YESTERDAY, "crm", None, 1, 1), (TODAY, "crm", None, 0, 1)]


@_DB_GATE
async def test_each_custom_app_has_its_own_row(w) -> None:
    ana = w.person()
    app = w.app(ana)
    w.seen(ana, "custom-app", at(9), app)
    w.seen(ana, "custom-app", at(9, 1), app)
    w.seen(ana, "custom-app", at(12))
    await _compute(w)
    assert w.totals(ana) == [
        (TODAY, "custom-app", app, 1, 2), (TODAY, "custom-app", None, 1, 1)]


@_DB_GATE
async def test_a_second_run_gives_the_same_rows_and_an_old_day_stays(w) -> None:
    ana = w.person()
    old = FIRST - timedelta(days=1)
    w.seen(ana, "crm", at(10, day=old))
    await _compute(w, now=NOW - timedelta(days=1))
    w.seen(ana, "crm", at(10, day=FIRST))
    await _compute(w)
    rows = w.totals(ana)
    assert rows == [(old, "crm", None, 1, 1), (FIRST, "crm", None, 1, 1)]
    await _compute(w)
    assert w.totals(ana) == rows
    # A row that went is out of the days that the job computes again.
    w.run(w.a, "DELETE FROM usage_minute")
    await _compute(w)
    assert w.totals(ana) == rows[:1]


@_DB_GATE
async def test_two_runs_at_the_same_time_give_one_set_of_rows(w) -> None:
    ana = w.person()
    w.seen(ana, "crm", at(10))
    async with tenant_engine_scope(w.dsn):
        await asyncio.gather(*(_compute(w) for _ in range(4)))
    assert w.totals(ana) == [(TODAY, "crm", None, 1, 1)]


@_DB_GATE
async def test_the_totals_of_one_org_hold_no_row_of_another(w) -> None:
    ana, bo = w.person(), w.person(w.b)
    w.seen(ana, "crm", at(10))
    w.seen(bo, "crm", at(10))
    w.app(bo, at(10))
    await _compute(w)
    assert len(w.totals(ana)) == 1
    assert w.totals(bo) == [] and w.totals(bo, "act") == []


# ── Acts (§4.2) ─────────────────────────────────────────────────────────────


@pytest.fixture
def on(w) -> World:
    """The flag was on before the window: one presence row of another member."""
    w.seen(w.person(), "crm", at(10, day=FIRST - timedelta(days=5)))
    return w


def _each_act(w: World, who: dict, when: datetime, *, by: str | None = None) -> str:
    """One real row of each act, by *who*, or by the actor *by*."""
    actor = who["email"].upper() if by is None else by
    owner = {**who, "email": actor}
    app = w.app(owner, when)
    w.audit(who, app, "publish", when, by=actor, version=1)
    w.audit(who, app, "action", when, by=actor, action="grant_upsert", subject="org")
    w.audit(who, app, "action", when, by=actor, op="package.share", count=1)
    w.person(who["org"], invited_by=actor, invited_at=when, status="invited")
    w.run(who["org"], (
        "INSERT INTO integration_connections (organization_id, provider, owning_app, scope_kind, "
        "status, provider_meta, connected_by, created_at) VALUES (CAST(:org AS uuid), :p, "
        "'integrations', 'org', 'connected', '{}', :e, :t)"),
        p=f"usg{uuid.uuid4().hex[:8]}", e=actor, t=when)
    w.run(who["org"], (
        "INSERT INTO agent_connection (organization_id, member_email, client_id, scopes, "
        "expires_at, created_at) VALUES (CAST(:org AS uuid), :e, 'usg', "
        "ARRAY['projects:read'], now() + interval '1 day', :t)"), e=actor, t=when)
    flow = w.run(who["org"], (
        "INSERT INTO workflows (name, owner_email, created_at, organization_id) "
        "VALUES ('usg', :e, :t, CAST(:org AS uuid)) RETURNING CAST(id AS text) AS id"),
        e=actor, t=when)[0]["id"]
    _run_row(w, who, flow, actor, when)
    return app


def _run_row(w: World, who: dict, flow: str, by: str, when: datetime, *,
             trigger: str = "manual", mode: str | None = None) -> None:
    w.run(who["org"], (
        "INSERT INTO workflow_runs (workflow_id, workflow_name, version, trigger_kind, status, "
        "started_by, started_at, run_mode, organization_id) VALUES (CAST(:f AS uuid), 'usg', 1, "
        ":k, 'succeeded', :e, :t, :m, CAST(:org AS uuid))"), f=flow, k=trigger, e=by, t=when, m=mode)


def _acts(w: World, who: dict) -> dict[str, tuple]:
    rows = w.totals(who, "act")
    assert all(r[4] == 0 for r in rows)
    assert len({r[1] for r in rows}) == len(rows)
    return {key: (day, app, count) for day, key, app, count, _m in rows}


@_DB_GATE
async def test_each_act_counts_one_row_of_the_person(w, on) -> None:
    ana = w.person()
    app = _each_act(w, ana, at(10))
    await _compute(w)
    assert _acts(w, ana) == {
        "app_made": (TODAY, app, 1), "app_published": (TODAY, app, 1),
        "app_shared": (TODAY, app, 2), "person_invited": (TODAY, None, 1),
        "tool_connected": (TODAY, None, 1), "assistant_connected": (TODAY, None, 1),
        "workflow_made": (TODAY, None, 1), "workflow_run": (TODAY, None, 1)}
    assert set(_acts(w, ana)) == ACT_KEYS


@_DB_GATE
@pytest.mark.parametrize("actor", ["system:internal", "scheduler", "crm", "", "gone@usg.test"])
async def test_an_act_of_a_background_actor_does_not_count(w, on, actor) -> None:
    ana = w.person()
    _each_act(w, ana, at(10), by=actor)
    await _compute(w)
    # The fixture `promoted` seeds an owner with two apps, made at the real time.
    assert w.run(w.a, (
        "SELECT u.email, d.key FROM usage_day d JOIN app_user u ON u.id = d.user_id "
        "WHERE d.kind = 'act' AND u.email <> :owner"), owner=w.ns.owner_email) == []


@_DB_GATE
async def test_the_rows_that_are_not_the_act_do_not_count(w, on) -> None:
    ana = w.person()
    old = NOW - timedelta(days=30)
    app = w.app(ana, old)
    w.audit(ana, app, "publish", at(10), repair_of=str(uuid.uuid4()))
    w.audit(ana, app, "publish", at(10), op="package.repair_pin")
    w.audit(ana, app, "publish", at(10), via="mcp:assistant.example")
    w.audit(ana, app, "action", at(10), via="mcp:assistant.example", op="package.share")
    w.audit(ana, app, "action", at(10), action="grant_remove")
    w.audit(ana, app, "action", at(10), op="upload")
    w.audit(ana, app, "open", at(10))
    flow = w.run(w.a, (
        "INSERT INTO workflows (name, owner_email, created_at, organization_id) "
        "VALUES ('usg', :e, :t, CAST(:org AS uuid)) RETURNING CAST(id AS text) AS id"),
        e=ana["email"], t=old)[0]["id"]
    _run_row(w, ana, flow, ana["email"], at(10), mode="safe")
    for trigger in ("schedule", "event", "webhook", "api"):
        _run_row(w, ana, flow, ana["email"], at(10), trigger=trigger)
    await _compute(w)
    assert w.totals(ana, "act") == []


@_DB_GATE
async def test_an_app_that_an_outside_agent_made_does_not_count(w, on) -> None:
    ana = w.person()
    theirs, mine, _old = (w.app(ana, at(10)) for _ in range(3))
    w.audit(ana, theirs, "action", at(10), op="package.create", via="mcp:assistant.example")
    w.audit(ana, mine, "action", at(10), op="package.create")
    # `via` of another act of the app says nothing of its maker.
    w.audit(ana, mine, "action", at(10), op="package.data_read", via="mcp:assistant.example")
    await _compute(w)
    got = {r[2] for r in w.totals(ana, "act") if r[1] == "app_made"}
    assert got == {mine, _old}, "an old app has no `via`, and counts as made by a person"


@_DB_GATE
async def test_no_act_from_before_the_first_presence_day_counts(w) -> None:
    """The flag came on for the org yesterday, and its people worked before it."""
    ana, bo = w.person(), w.person(w.b)
    days = (FIRST, YESTERDAY, TODAY)
    for day in days:
        w.app(ana, at(9, day=day))
    w.seen(bo, "crm", at(10, day=FIRST - timedelta(days=9)))  # The floor of another org.
    await _compute(w)
    assert w.totals(ana, "act") == [], "no presence, so no proof that the flag was on"
    w.seen(ana, "crm", at(0, 5, day=YESTERDAY))
    await _compute(w)
    assert [r[0] for r in w.totals(ana, "act")] == [YESTERDAY, TODAY]


@_DB_GATE
async def test_the_floor_stays_when_the_minute_rows_go(w) -> None:
    ana = w.person()
    w.app(ana, at(9, day=FIRST))
    w.run(w.a, "INSERT INTO usage_day (organization_id, user_id, day, kind, key, count) VALUES "
               "(CAST(:org AS uuid), CAST(:u AS uuid), :d, 'module', 'crm', 1)",
          u=ana["id"], d=TODAY - timedelta(days=40))
    w.seen(ana, "crm", at(10))
    await _compute(w)
    assert [r[0] for r in w.totals(ana, "act")] == [FIRST]


@_DB_GATE
async def test_an_act_falls_on_its_india_day(w, on) -> None:
    ana = w.person()
    for when in (at(23, 59, day=YESTERDAY), at(0, 0), at(23, 59, day=FIRST - timedelta(days=1))):
        w.app(ana, when)
    await _compute(w)
    assert [(r[0], r[1], r[3]) for r in w.totals(ana, "act")] == [
        (YESTERDAY, "app_made", 1), (TODAY, "app_made", 1)]


@_DB_GATE
async def test_an_act_from_before_the_membership_does_not_count(w, on) -> None:
    """A purge keeps the apps, the workflows and the audit rows. The same
    address is invited again on the same day, and only the new acts count."""
    ana = w.person()
    _each_act(w, ana, at(9))
    await _compute(w)
    assert set(_acts(w, ana)) == ACT_KEYS
    w.run(w.a, "DELETE FROM app_user WHERE id = CAST(:u AS uuid)", u=ana["id"])
    assert w.totals(ana, "act") == []

    again = w.person(email=ana["email"].lower(), created=at(11))
    assert w.run(w.a, "SELECT 1 AS x FROM apps WHERE lower(owner_email) = :e",
                 e=ana["email"].lower()), "the purge kept the app"
    await _compute(w)
    assert w.totals(again, "act") == []
    new = w.app(again, at(11, 30))
    await _compute(w)
    assert _acts(w, again) == {"app_made": (TODAY, new, 1)}


@_DB_GATE
async def test_the_real_purge_and_a_second_invitation(w, on, monkeypatch) -> None:
    """The product's own purge, and then the same address again."""
    from gateway.routes.admin import members
    from gateway.routes.admin._common import get_member
    from gateway.routes.crm import questions

    async def no_keys(_org: str, _email: str) -> int:
        return 0

    async def an_owner_stays(*_a, **_k) -> None:
        return None

    monkeypatch.setattr(questions, "forget_member_keys", no_keys)
    monkeypatch.setattr(members, "assert_owner_survives", an_owner_stays)
    ana = w.person()
    app = _each_act(w, ana, at(9))
    w.seen(ana, "crm", at(9))
    await _compute(w)
    async with tenant_engine_scope(w.dsn), tenant_session(w.a) as db:
        member = await get_member(db, w.a, ana["email"].lower())
        deleted, _kept, _plans = await members.purge_member_rows(
            db, w.a, member, actor_email=w.ns.owner_email)
    assert (deleted["usage_minutes"], deleted["usage_days"]) == (1, 9)
    assert w.run(w.a, "SELECT 1 AS x FROM apps WHERE id = CAST(:i AS uuid)", i=app)
    again = w.person(email=ana["email"].lower(), created=at(11))
    await _compute(w)
    assert w.totals(again) == [] and w.totals(again, "act") == []


# ── The job ─────────────────────────────────────────────────────────────────


def _jobs(w: World, org: str | None = None) -> list[tuple]:
    return [(r["dedupe_key"], r["state"]) for r in w.run(org or w.a, (
        "SELECT dedupe_key, state FROM jobs WHERE kind = 'usage_totals' ORDER BY dedupe_key"))]


@pytest.fixture
def only_usage(monkeypatch):
    """The worker holds this kind and this hook only."""
    entry = worker._HANDLERS[usage_totals.KIND]
    monkeypatch.setattr(worker, "_HANDLERS", {usage_totals.KIND: entry})
    monkeypatch.setattr(worker, "seed_hooks", [usage_totals.seed])
    monkeypatch.setattr(worker, "_SEEDED", {})


@_DB_GATE
async def test_the_worker_runs_an_hour_once(w, only_usage, monkeypatch) -> None:
    ana = w.person()
    w.seen(ana, "crm", at(10))
    ran: list[datetime] = []
    real = usage_totals.compute

    async def counted(db, now):
        ran.append(now)
        await real(db, now)

    monkeypatch.setattr(usage_totals, "compute", counted)
    async with tenant_engine_scope(w.dsn):
        for minutes in (0, 5, 15, 29):  # 08:30 to 08:59 UTC: one hour, three buckets
            await worker.run_org(w.a, NOW + timedelta(minutes=minutes))
        assert _jobs(w) == [("usage_totals:2026-12-28T08", "done")]
        assert len(ran) == 1
        await worker.run_org(w.a, NOW + timedelta(minutes=30))
    assert _jobs(w) == [("usage_totals:2026-12-28T08", "done"),
                        ("usage_totals:2026-12-28T09", "done")]
    assert len(ran) == 2
    assert w.totals(ana) == [(TODAY, "crm", None, 1, 1)]


@_DB_GATE
async def test_a_job_that_fails_writes_no_row(w, only_usage, monkeypatch) -> None:
    ana = w.person()
    w.seen(ana, "crm", at(10))
    monkeypatch.setitem(usage_totals.ACT_SOURCES, "app_made", "SELECT 1 / 0, 'x', now()")
    async with tenant_engine_scope(w.dsn):
        await worker.run_org(w.a, NOW)
    assert _jobs(w) == [("usage_totals:2026-12-28T08", "queued")]
    assert w.totals(ana) == []


@_DB_GATE
async def test_off_seeds_no_job_and_computes_nothing(w, only_usage, monkeypatch) -> None:
    ana = w.person()
    w.seen(ana, "crm", at(10))
    async with tenant_engine_scope(w.dsn):
        await usage_totals.seed(w.a, NOW)  # The flag was on, and now it goes off.
        monkeypatch.setenv("USAGE_PRESENCE_ORGS", w.b)
        get_settings.cache_clear()
        await worker.run_org(w.a, NOW + timedelta(hours=1))
    assert _jobs(w) == [("usage_totals:2026-12-28T08", "done")]
    assert w.totals(ana) == []


def test_the_hooks_are_registered() -> None:
    usage_totals.register(replace=True)
    assert worker.seed_hooks.count(usage_totals.seed) == 1
    assert worker.prune_hooks.count(usage_totals.prune_hook) == 1
    assert worker.effects()[usage_totals.KIND] == ("own_rows", None)


# ── The prune ───────────────────────────────────────────────────────────────


@_DB_GATE
@pytest.mark.parametrize("flag", ["*", ""])
async def test_the_prune_keeps_30_days_of_minutes_and_60_of_totals(w, monkeypatch, flag) -> None:
    """It runs with the flag off too, so a flip off keeps no row for longer."""
    monkeypatch.setenv("USAGE_PRESENCE_ORGS", flag)
    get_settings.cache_clear()
    ana, bo = w.person(), w.person(w.b)
    for who in (ana, bo):
        for days in (29, 31):
            w.seen(who, "crm", at(10, day=TODAY - timedelta(days=days)))
        for days in (60, 61):
            w.run(who["org"], (
                "INSERT INTO usage_day (organization_id, user_id, day, kind, key, count) "
                "VALUES (CAST(:org AS uuid), CAST(:u AS uuid), :d, 'module', 'crm', 1)"),
                u=who["id"], d=TODAY - timedelta(days=days))
    await w.in_org(w.a, lambda db: usage_totals.prune_hook(db, TODAY))
    assert [r["minute"] for r in w.minutes(ana)] == [at(10, day=TODAY - timedelta(days=29))]
    assert [r[0] for r in w.totals(ana)] == [TODAY - timedelta(days=60)]
    assert (len(w.minutes(bo)), len(w.totals(bo))) == (2, 2), "another org keeps its rows"


@_DB_GATE
async def test_a_prune_that_fails_keeps_the_transaction_usable(w, monkeypatch) -> None:
    monkeypatch.setattr(usage_totals, "_PRUNE_DAYS_SQL", "DELETE FROM usage_nothing WHERE :before")

    async def go(db):
        await usage_totals.prune_hook(db, TODAY)
        return (await db.execute(text("SELECT 1"))).scalar()

    assert await w.in_org(w.a, go) == 1
