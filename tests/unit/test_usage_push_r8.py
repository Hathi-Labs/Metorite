"""USG-3 (task 7036): the push and the forget of the box, on a real database (R8).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §5.3. The clock is 14:00 on
28 December 2026 in India (``_usage_r8.NOW``). The Console is the fake of
``_usage_console.py``, and one test runs the real one.

How to run: as ``test_usage_rls_r8.py`` says. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import os
import time
import uuid
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("fastapi")

from acb_auth import console_resolve
from acb_common.db import tenant_session
from acb_common.settings import get_settings
from gateway import usage_push, usage_totals
from gateway.jobs import queue, worker
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit._usage_console import DAYS, FORGET, FakeConsole, drip
from tests.unit._usage_r8 import NOW, TODAY, World, clean
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = next((ROOT / "infra" / "postgres").glob("[0-9]*_usage_push.sql"))
TABLES = ("usage_push_mark", "usage_push_member", "usage_forget", "usage_push_refused")
YESTERDAY = TODAY - timedelta(days=1)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_usage_push_r8.py" in r8_lists.must_run()


class Box(World):
    """The world of USG-2, with the push and a Console."""

    console: FakeConsole

    def slug(self, org: str) -> str:
        return self.run(org, "SELECT slug FROM organization WHERE id = CAST(:org AS uuid)")[0]["slug"]

    def member(self, org: str | None = None, **over) -> dict[str, str]:
        """A person of the box who is a member on the Console too."""
        who = self.person(org, **over)
        self.console.members[self.slug(who["org"])].add(who["email"].lower())
        return who

    def used(self, who: dict, day: date = TODAY, key: str = "crm", minutes: int = 5) -> None:
        self.run(who["org"], (
            "INSERT INTO usage_day (organization_id, user_id, day, kind, key, count, minutes) "
            "VALUES (CAST(:org AS uuid), CAST(:u AS uuid), :d, 'module', :k, 1, :m)"),
            u=who["id"], d=day, k=key, m=minutes)

    def marks(self, who: dict) -> list[date]:
        return [r["day"] for r in self.run(who["org"], (
            "SELECT day FROM usage_push_mark WHERE user_id = CAST(:u AS uuid) ORDER BY day"),
            u=who["id"])]

    def was_sent(self, who: dict) -> bool:
        return bool(self.run(who["org"], (
            "SELECT 1 AS x FROM usage_push_member WHERE user_id = CAST(:u AS uuid)"), u=who["id"]))

    def forgets(self, org: str | None = None) -> list[str]:
        return [r["email"] for r in self.run(org or self.a, (
            "SELECT email FROM usage_forget WHERE organization_id = CAST(:org AS uuid) ORDER BY 1"))]

    def later(self, minutes: int = 60) -> None:
        """Each forget row waits *minutes* longer. Its age is on the database clock."""
        self.run(self.a, "UPDATE usage_forget SET created_at = created_at "
                         "- make_interval(mins => CAST(:m AS integer))", m=minutes)

    def held(self, who: dict) -> list[date]:
        return sorted(k[2] for k in self.console.held if k[1] == who["email"].lower())

    async def push(self, org: str | None = None, now=NOW) -> bool:
        async with tenant_engine_scope(self.dsn):
            return await usage_push.push_org(org or self.a, now)

    async def purge_in(self, db, who: dict) -> dict[str, int]:
        from gateway.routes.admin import members
        from gateway.routes.admin._common import get_member

        member = await get_member(db, who["org"], who["email"].lower())
        deleted, _kept, _plans = await members.purge_member_rows(
            db, who["org"], member, actor_email=self.ns.owner_email)
        return deleted

    async def purge(self, who: dict) -> dict[str, int]:
        async with tenant_engine_scope(self.dsn), tenant_session(who["org"]) as db:
            return await self.purge_in(db, who)


@pytest.fixture
def w(promoted, monkeypatch):  # noqa: F811 — a fixture
    from gateway.routes.admin import members
    from gateway.routes.crm import questions

    async def nothing(*_a, **_k):
        return 0

    monkeypatch.setattr(questions, "forget_member_keys", nothing)
    monkeypatch.setattr(members, "assert_owner_survives", nothing)
    for name in ("USAGE_PRESENCE_ORGS", "USAGE_PUSH_ORGS"):
        monkeypatch.setenv(name, "*")
    monkeypatch.setenv("JOB_QUEUE", "1")
    for module in (usage_push, usage_totals):
        monkeypatch.setattr(module, "_now", lambda: NOW)
    monkeypatch.setattr(usage_push, "_turns", usage_push.Turns())
    world = Box(promoted)
    world.console = FakeConsole(TODAY).wire(monkeypatch)
    for org in (world.a, world.b):
        world.console.members[world.slug(org)] = set()
    clean(world)
    yield world
    clean(world)
    get_settings.cache_clear()


def _flag(monkeypatch, value: str) -> None:
    monkeypatch.setenv("USAGE_PUSH_ORGS", value)
    get_settings.cache_clear()


# ── What is sent ────────────────────────────────────────────────────────────


@_DB_GATE
async def test_the_same_push_twice_sends_nothing_new(w) -> None:
    ana, bo = w.member(), w.member()
    app = w.app(ana)
    w.used(ana)
    w.used(ana, YESTERDAY, "tasks")
    w.used(bo)
    w.run(w.a, "INSERT INTO usage_day (organization_id, user_id, day, kind, key, app_id, count) "
               "VALUES (CAST(:org AS uuid), CAST(:u AS uuid), :d, 'act', 'app_made', "
               "CAST(:a AS uuid), 2)", u=ana["id"], d=TODAY, a=app)
    assert await w.push() is True
    assert [b["day"] for _p, b in w.console.calls] == ["2026-12-28", "2026-12-27"]
    assert w.console.held[(w.slug(w.a), ana["email"].lower(), TODAY)] == [
        {"kind": "act", "key": "app_made", "app_id": app, "count": 2, "minutes": 0},
        {"kind": "module", "key": "crm", "app_id": None, "count": 1, "minutes": 5}]
    assert (w.marks(ana), w.marks(bo)) == ([YESTERDAY, TODAY], [TODAY])
    assert w.console.reports == []
    assert await w.push() is True
    assert len(w.console.calls) == 2, "nothing changed, so nothing goes"
    assert w.console.reports == [(w.slug(w.a), "2026-12-28")]


@_DB_GATE
async def test_the_box_reports_in_when_it_has_nothing_to_send(w, monkeypatch) -> None:
    here = (w.slug(w.a), "2026-12-28")
    assert await w.push() is True
    assert (w.console.reports, w.console.calls) == ([here], []), "an org with no use at all"
    ana = w.member()
    w.used(ana, YESTERDAY)
    await w.push()
    assert w.held(ana) == [YESTERDAY]
    assert w.console.reports == [here] * 2, "a push of an older day does not measure today"
    # The one person of the batch waits for a forget, so no push went.
    bo = w.member()
    w.used(bo)
    w.run(w.a, "INSERT INTO usage_forget (organization_id, email) "
               "VALUES (CAST(:org AS uuid), :e)", e=bo["email"].lower())
    await w.push()
    assert w.console.reports == [here] * 3 and w.held(bo) == []
    # A forget that fails and a flag that is off send no report.
    w.console.fault = lambda path: 503 if path == FORGET else None
    with pytest.raises(usage_push.UsagePushFailed, match="HTTP 503"):
        await w.push()
    w.console.fault = lambda _path: None
    _flag(monkeypatch, "")
    await w.push()
    assert w.console.reports == [here] * 3


@_DB_GATE
async def test_an_org_with_the_capture_off_sends_no_report(w, monkeypatch) -> None:
    """The totals stop with the capture. A report would say that nobody was active."""
    ana = w.member()
    w.used(ana, YESTERDAY)
    monkeypatch.setenv("USAGE_PRESENCE_ORGS", w.b)
    get_settings.cache_clear()
    assert await w.push() is True
    assert w.held(ana) == [YESTERDAY] and w.console.reports == []
    assert await w.push() is True
    assert w.console.reports == [], "also with nothing to send"


@_DB_GATE
async def test_a_day_with_a_refused_batch_is_not_measured_until_it_is_accepted(w) -> None:
    """A quiet run marks the day, and then a batch of it is refused. Without
    ``not_measured`` the Console would show 0 people for the day. Three days."""
    slug, ana = w.slug(w.a), w.member()
    w.console.refuse = lambda _body: True
    for n in range(3):
        day, now = TODAY + timedelta(days=n), NOW + timedelta(days=n)
        w.console.today = day
        with contextlib.suppress(usage_push.UsagePushFailed):  # The older days go once more.
            await w.push(now=now)
        assert (slug, day) in w.console.measured
        w.used(ana, day)
        with pytest.raises(usage_push.UsagePushFailed, match="refused 1 of 1 batches"):
            await w.push(now=now)
        assert (slug, day) not in w.console.measured
        for _ in range(2):  # The same content does not go again, so these are quiet.
            assert await w.push(now=now) is True
        assert w.console.measured == set()
        assert w.console.unmeasured == [
            (slug, (TODAY + timedelta(days=m)).isoformat()) for m in range(n + 1)], "once for each day"
    # An accepted person measures the day again.
    w.console.refuse = lambda _body: False
    w.used(ana, day, "tasks")
    await w.push(now=now)
    assert w.console.measured == {(slug, day)}
    await w.push(now=now)
    assert len(w.console.unmeasured) == 3


@_DB_GATE
@pytest.mark.parametrize("fault", [503, 422])
async def test_a_not_measured_that_fails_goes_again(w, fault) -> None:
    slug, ana = w.slug(w.a), w.member()
    w.used(ana, YESTERDAY)
    w.console.refuse = lambda _body: True
    w.console.unmeasured_fault = fault
    for _ in range(2):
        with pytest.raises(usage_push.UsagePushFailed, match=f"HTTP {fault}"):
            await w.push()
    w.console.unmeasured_fault = None
    assert await w.push() is True
    assert await w.push() is True
    assert w.console.unmeasured == [(slug, YESTERDAY.isoformat())] * 3
    assert w.console.measured == {(slug, TODAY)}, "the report of today goes all the same"


@_DB_GATE
@pytest.mark.parametrize("bad", [0, 1])
async def test_an_accepted_batch_beside_a_refused_one_keeps_the_count(w, monkeypatch, bad) -> None:
    monkeypatch.setattr(usage_push, "PEOPLE", 1)
    people = sorted((w.member() for _ in range(2)), key=lambda who: who["id"])
    for who in people:
        w.used(who)
    w.console.refuse = lambda b: b["people"][0]["email"] == people[bad]["email"].lower()
    with pytest.raises(usage_push.UsagePushFailed, match="refused 1 of 2 batches"):
        await w.push()
    # The Console hears it, and it keeps the day, because the day has a total.
    assert w.console.unmeasured == [(w.slug(w.a), TODAY.isoformat())]
    assert w.console.measured == {(w.slug(w.a), TODAY)}
    assert w.held(people[1 - bad]) == [TODAY]


@_DB_GATE
async def test_an_old_refusal_goes(w) -> None:
    ana = w.member()
    w.used(ana)
    w.console.refuse = lambda _body: True
    with pytest.raises(usage_push.UsagePushFailed):
        await w.push()
    w.console.today += timedelta(days=40)
    await w.push(now=NOW + timedelta(days=40))
    assert w.run(w.a, "SELECT day FROM usage_push_refused") == []


@_DB_GATE
async def test_a_run_past_its_time_sends_no_report(w, monkeypatch) -> None:
    monkeypatch.setattr(usage_push, "BUDGET_S", -1.0)
    assert await w.push() is False
    assert w.console.reports == []


@_DB_GATE
async def test_only_the_person_and_day_that_changed_goes_again(w) -> None:
    ana, bo = w.member(), w.member()
    for who in (ana, bo):
        w.used(who)
        w.used(who, YESTERDAY)
    await w.push()
    w.console.calls.clear()
    w.used(ana, YESTERDAY, "tasks")
    await w.push()
    assert w.console.sent() == [(ana["email"].lower(), YESTERDAY, 2)]


@_DB_GATE
async def test_a_person_whose_rows_fall_to_none_is_cleared(w) -> None:
    ana = w.member()
    w.used(ana)
    await w.push()
    assert w.held(ana) == [TODAY]
    w.run(w.a, "DELETE FROM usage_day")
    w.console.calls.clear()
    await w.push()
    assert w.console.sent() == [(ana["email"].lower(), TODAY, 0)]
    assert (w.held(ana), w.marks(ana)) == ([], [])
    await w.push()
    assert len(w.console.calls) == 1


@_DB_GATE
async def test_a_dropped_person_has_no_mark_and_goes_again(w) -> None:
    ana, new = w.member(), w.person()
    w.used(ana)
    w.used(new)
    await w.push()
    assert (w.marks(ana), w.marks(new)) == ([TODAY], [])
    assert w.was_sent(new), "the address went out, so a purge must forget it"
    w.console.members[w.slug(w.a)].add(new["email"].lower())
    w.console.calls.clear()
    w.console.today += timedelta(days=1)
    await w.push(now=NOW + timedelta(days=1))
    assert w.console.sent() == [(new["email"].lower(), TODAY, 1)]
    assert w.marks(new) == [TODAY]


@_DB_GATE
async def test_a_dropped_person_is_tried_once_a_day(w) -> None:
    ana, gone = w.member(), w.person()
    for who in (ana, gone):
        w.used(who)
        w.used(who, YESTERDAY)
    await w.push()
    tries = [d for e, d, _n in w.console.sent() if e == gone["email"].lower()]
    assert tries == [TODAY], "the other days of the run do not carry the address again"
    assert w.marks(ana) == [YESTERDAY, TODAY]
    w.console.calls.clear()
    await w.push(now=NOW + timedelta(hours=9))  # 23:00 of the same India day.
    assert w.console.calls == []
    w.console.today += timedelta(days=1)
    await w.push(now=NOW + timedelta(hours=11))
    assert [e for e, _d, _n in w.console.sent()] == [gone["email"].lower()]
    assert w.marks(gone) == []


@_DB_GATE
@pytest.mark.parametrize("status", [413, 422])
async def test_a_refused_day_goes_again_only_with_other_content(w, monkeypatch, status) -> None:
    lines: list[tuple] = []
    monkeypatch.setattr(usage_push._log, "warning",
                        lambda event, **kw: lines.append((event, kw)), raising=False)
    ana = w.member()
    for back in range(3):
        w.used(ana, TODAY - timedelta(days=back))
    w.console.refusal = status
    w.console.refuse = lambda body: body["day"] == TODAY.isoformat()
    with pytest.raises(usage_push.UsagePushFailed, match=r"^the Console refused 1 of 3 batches$"):
        await w.push()
    assert w.held(ana) == [TODAY - timedelta(days=2), YESTERDAY], "the older days go on"
    assert lines == [("usage_push.refused", {"org": w.a, "people": 1, "answer": f"HTTP {status}"})]
    assert w.console.unmeasured == [(w.slug(w.a), TODAY.isoformat())]
    w.console.calls.clear()
    w.console.refuse = lambda _body: False
    assert await w.push() is True
    assert w.console.calls == [], "the same content waits for the next day"
    w.used(ana, TODAY, "tasks")
    assert await w.push() is True
    assert w.console.sent() == [(ana["email"].lower(), TODAY, 2)]
    assert w.held(ana)[-1] == TODAY


@_DB_GATE
async def test_refused_content_goes_again_once_a_day(w) -> None:
    """A repair of the Console heals the days with no act of a person."""
    ana, bo = w.member(), w.member()
    w.used(ana)
    w.used(bo)
    await w.push()
    w.used(ana, TODAY, "tasks")
    w.run(w.a, "DELETE FROM usage_day WHERE user_id = CAST(:u AS uuid)", u=bo["id"])
    w.console.refuse = lambda _body: True
    for n in range(3):  # Ana has new rows, and the rows of bo are to be cleared.
        w.console.today = TODAY + timedelta(days=n)
        w.console.calls.clear()
        with pytest.raises(usage_push.UsagePushFailed, match="refused 2 of 2 batches"):
            await w.push(now=NOW + timedelta(days=n))
        assert len(w.console.calls) == 3, "both, and then each one"
        for _ in range(2):
            await w.push(now=NOW + timedelta(days=n, hours=1))
        assert len(w.console.calls) == 3
    w.console.refuse = lambda _body: False
    w.console.today += timedelta(days=1)
    await w.push(now=NOW + timedelta(days=3))
    assert (w.held(ana), w.held(bo), w.marks(bo)) == ([TODAY], [], [])
    assert (w.slug(w.a), TODAY) in w.console.measured
    w.console.calls.clear()
    w.console.today += timedelta(days=1)
    await w.push(now=NOW + timedelta(days=4))
    assert w.console.calls == []


@_DB_GATE
async def test_one_bad_person_holds_back_only_that_person(w) -> None:
    people = [w.member() for _ in range(8)]
    for who in people:
        w.used(who)
    bad = people[3]["email"].lower()
    w.console.refuse = lambda body: any(p["email"] == bad for p in body["people"])
    with pytest.raises(usage_push.UsagePushFailed, match="refused 1 of 4 batches"):
        await w.push()
    assert [len(b["people"]) for _p, b in w.console.calls].count(1) == 2
    assert len(w.console.calls) == 7
    assert [w.held(who) for who in people] == [[TODAY]] * 3 + [[]] + [[TODAY]] * 4
    assert (w.slug(w.a), TODAY) in w.console.measured
    await w.push()
    assert len(w.console.calls) == 7


@_DB_GATE
async def test_the_split_of_refused_batches_has_an_end(w, monkeypatch) -> None:
    monkeypatch.setattr(usage_push, "SPLITS", 10)
    for _ in range(40):
        w.used(w.member())
    w.console.refuse = lambda _body: True
    with pytest.raises(usage_push.UsagePushFailed, match="refused 11 of 11 batches"):
        await w.push()
    assert len(w.console.calls) == 21, "the batch, and 20 calls of its parts"
    assert sum(len(b["people"]) for _p, b in w.console.calls) > 40
    await w.push()
    assert len(w.console.calls) == 21, "no part goes again on this day"


@_DB_GATE
async def test_the_bad_people_of_one_day_do_not_stop_the_split_of_an_older_day(w) -> None:
    """12 bad people on the newest day, and one of them beside 7 good ones before it."""
    bad = [w.member() for _ in range(12)]
    good = [w.member() for _ in range(7)]
    for who in bad:
        w.used(who)
    for who in (*good, bad[0]):
        w.used(who, YESTERDAY)
    no = {who["email"].lower() for who in bad}
    w.console.refuse = lambda body: any(p["email"] in no for p in body["people"])
    with pytest.raises(usage_push.UsagePushFailed, match="refused 13 of"):
        await w.push()
    assert [w.held(who) for who in good] == [[YESTERDAY]] * 7


@_DB_GATE
async def test_each_day_gets_a_part_of_the_halvings_and_the_run_has_a_limit(w, monkeypatch) -> None:
    monkeypatch.setattr(usage_push, "SPLITS", 9)
    days = [TODAY - timedelta(days=n) for n in range(3)]
    for _ in range(12):
        who = w.member()
        for day in days:
            w.used(who, day)
    w.console.refuse = lambda _body: True
    with pytest.raises(usage_push.UsagePushFailed, match="refused 12 of 12 batches"):
        await w.push()
    calls = [date.fromisoformat(b["day"]) for _p, b in w.console.calls]
    assert [calls.count(day) for day in days] == [7, 7, 7], "the batch and 3 halvings"


@_DB_GATE
@pytest.mark.parametrize("status", [408, 503])
async def test_a_busy_console_gets_the_same_content_in_the_next_run(w, status) -> None:
    ana, bo = w.member(), w.member(w.b)
    w.used(ana)
    w.used(bo)
    w.console.fault = lambda _path: status
    for org in (w.a, w.b):  # Two customers in a row.
        with pytest.raises(usage_push.UsagePushFailed, match=f"HTTP {status}"):
            await w.push(org)
    assert [usage_push._turns.wait_until(org, NOW) for org in (w.a, w.b, "c")] == [None] * 3
    assert w.console.unmeasured == [] and w.marks(ana) == []
    w.console.fault = lambda _path: None
    assert await w.push() is True
    assert w.held(ana) == [TODAY]


@_DB_GATE
@pytest.mark.parametrize("status", [408, 413, 422, 503])
async def test_a_forget_that_the_console_does_not_take_stays(w, status) -> None:
    """No status may end a forget. The person would stay in the Console."""
    ana = w.member()
    w.used(ana)
    w.run(w.a, "INSERT INTO usage_forget (organization_id, email) "
               "VALUES (CAST(:org AS uuid), 'gone@usg.test')")
    w.later()
    w.console.fault = lambda path: status if path == FORGET else None
    with pytest.raises(usage_push.UsagePushFailed, match=f"HTTP {status}"):
        await w.push()
    assert w.console.paths() == [FORGET] and w.forgets() == ["gone@usg.test"]
    assert [usage_push._turns.wait_until(org, NOW) for org in (w.a, w.b)] == [None] * 2
    w.console.fault = lambda _path: None
    await w.push()
    assert w.forgets() == [] and w.held(ana) == [TODAY]


@_DB_GATE
async def test_a_refused_batch_does_not_stop_the_other_batches(w, monkeypatch) -> None:
    monkeypatch.setattr(usage_push, "PEOPLE", 1)
    people = [w.member() for _ in range(4)]
    for who in people:
        w.used(who)
    bad = {people[0]["email"].lower(), people[2]["email"].lower()}
    w.console.refuse = lambda body: body["people"][0]["email"] in bad
    with pytest.raises(usage_push.UsagePushFailed) as caught:
        await w.push()
    assert str(caught.value) == "the Console refused 2 of 4 batches"
    assert len(w.console.calls) == 4
    assert [w.held(who) for who in people] == [[], [TODAY], [], [TODAY]]


@_DB_GATE
async def test_the_job_looks_at_34_days_and_deletes_an_older_mark(w) -> None:
    ana = w.member()
    oldest = TODAY - timedelta(days=33)
    w.used(ana, oldest)
    w.used(ana, oldest - timedelta(days=1))
    await w.push()
    assert [d for _e, d, _n in w.console.sent()] == [oldest]
    assert w.marks(ana) == [oldest]
    w.console.today += timedelta(days=1)
    await w.push(now=NOW + timedelta(days=1))
    assert w.marks(ana) == []
    assert w.held(ana) == [oldest], "a day out of the window is not cleared"


@_DB_GATE
async def test_a_large_day_goes_in_parts(w, monkeypatch) -> None:
    monkeypatch.setattr(usage_push, "PEOPLE", 2)
    people = [w.member() for _ in range(5)]
    for who in people:
        w.used(who)
    assert await w.push() is True
    assert [len(b["people"]) for _p, b in w.console.calls] == [2, 2, 1]
    assert all(w.marks(who) == [TODAY] for who in people)


@_DB_GATE
async def test_a_run_past_its_time_starts_no_call_and_the_next_goes_on(w, monkeypatch) -> None:
    ana = w.member()
    w.used(ana)
    monkeypatch.setattr(usage_push, "BUDGET_S", -1.0)
    assert await w.push() is False
    assert w.console.calls == []
    monkeypatch.setattr(usage_push, "BUDGET_S", 30.0)
    assert await w.push() is True
    assert w.held(ana) == [TODAY]


# ── The org ─────────────────────────────────────────────────────────────────


@_DB_GATE
async def test_the_push_of_one_org_holds_no_row_of_another(w) -> None:
    ana, bo = w.member(), w.member(w.b)
    w.used(ana)
    w.used(bo)
    await w.push()
    assert {b["org_slug"] for _p, b in w.console.calls} == {w.slug(w.a)}
    assert (w.held(ana), w.held(bo), w.marks(bo)) == ([TODAY], [], [])


@_DB_GATE
async def test_an_alias_gives_the_slug_of_the_console(w, monkeypatch) -> None:
    ana = w.person()
    w.used(ana)
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"zz-console={w.a}")
    w.console.members["zz-console"] = {ana["email"].lower()}
    await w.push()
    assert [b["org_slug"] for _p, b in w.console.calls] == ["zz-console"]
    # The slug of B is now the Console name of A. B has no safe name, so nothing goes.
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{w.slug(w.b)}={w.a}")
    w.used(w.person(w.b))
    with pytest.raises(usage_push.UsagePushFailed, match="no Console slug"):
        await w.push(w.b)
    assert len(w.console.calls) == 1


@_DB_GATE
async def test_an_org_that_is_not_placed_on_the_box_gets_no_mark(w) -> None:
    ana = w.member()
    w.used(ana)
    w.used(ana, YESTERDAY)
    del w.console.members[w.slug(w.a)]
    with pytest.raises(usage_push.UsagePushFailed, match="HTTP 404"):
        await w.push()
    assert w.marks(ana) == [] and w.console.held == {}
    assert len(w.console.calls) == 1, "each other call would get the same answer"


@_DB_GATE
async def test_two_runs_of_one_org_never_overlap(w) -> None:
    ana = w.member()
    w.used(ana)
    inner: list[bool] = []

    async def again() -> None:
        inner.append(await usage_push.push_org(w.a, NOW))

    w.console.during = again
    assert await w.push() is True
    assert inner == [False]
    assert len(w.console.calls) == 1


# ── The forget ──────────────────────────────────────────────────────────────


@_DB_GATE
async def test_a_purged_person_is_forgotten_also_with_the_flag_off(w, monkeypatch) -> None:
    ana, bo = w.member(), w.member()
    for who in (ana, bo):
        w.used(who)
        w.used(who, YESTERDAY)
    await w.push()
    deleted = await w.purge(ana)
    assert (deleted["usage_push_marks"], deleted["usage_push_members"]) == (2, 1)
    assert w.forgets() == [ana["email"].lower()]
    _flag(monkeypatch, "")
    w.console.calls.clear()
    assert await w.push() is True
    assert w.console.paths() == [FORGET]
    assert (w.held(ana), w.held(bo)) == ([], [YESTERDAY, TODAY])
    assert w.forgets() == [ana["email"].lower()], "a second forget must go, an hour later"
    w.later(59)
    await w.push()
    assert w.forgets() == [ana["email"].lower()]
    w.later(1)
    await w.push()
    assert w.console.paths() == [FORGET] * 3 and w.forgets() == []
    assert await w.push() is True
    assert w.console.paths() == [FORGET] * 3


@_DB_GATE
async def test_a_person_who_was_never_sent_leaves_no_address(w) -> None:
    ana = w.member()
    w.used(ana)
    await w.purge(ana)
    assert w.forgets() == []


@_DB_GATE
async def test_a_purge_that_rolls_back_leaves_no_forget_row(w) -> None:
    ana = w.member()
    w.used(ana)
    await w.push()
    with pytest.raises(RuntimeError, match="late"):
        async with tenant_engine_scope(w.dsn), tenant_session(w.a) as db:
            await w.purge_in(db, ana)
            raise RuntimeError("late")
    assert w.forgets() == [] and w.was_sent(ana) and w.marks(ana) == [TODAY]


@_DB_GATE
async def test_a_forget_that_fails_stops_the_pushes_of_the_org(w) -> None:
    ana, bo = w.member(), w.member()
    w.used(ana)
    await w.push()
    await w.purge(ana)
    # The same address is invited again, and it has new totals.
    again = w.member(email=ana["email"])
    w.used(again)
    w.used(bo)
    w.console.calls.clear()
    w.console.fault = lambda path: 503 if path == FORGET else None
    with pytest.raises(usage_push.UsagePushFailed, match="HTTP 503"):
        await w.push()
    assert w.console.paths() == [FORGET]
    assert w.forgets() == [ana["email"].lower()] and not w.was_sent(again)
    # A young forget that got its 200 stops the pushes of that address only.
    w.console.fault = lambda _path: None
    await w.push()
    assert w.console.paths() == [FORGET, FORGET, DAYS]
    assert w.held(bo) == [TODAY]
    assert w.held(again) == [] and not w.was_sent(again)
    w.later()
    await w.push()
    assert w.held(again) == [TODAY] and w.forgets() == []
    assert w.console.paths()[3:] == [FORGET, DAYS]


@_DB_GATE
async def test_many_forgets_go_in_parts(w, monkeypatch) -> None:
    monkeypatch.setattr(usage_push, "FORGETS", 2)
    for n in range(5):
        w.run(w.a, "INSERT INTO usage_forget (organization_id, email) "
                   "VALUES (CAST(:org AS uuid), :e)", e=f"gone{n}@usg.test")
    assert await w.push() is True
    assert [len(b["emails"]) for _p, b in w.console.calls] == [2, 2, 1], "each row once"
    assert len(w.forgets()) == 5
    w.later()
    assert await w.push() is True
    assert [len(b["emails"]) for _p, b in w.console.calls] == [2, 2, 1] * 2
    assert w.forgets() == []


@_DB_GATE
async def test_a_second_purge_of_the_address_starts_the_hour_again(w) -> None:
    ana = w.member()
    w.used(ana)
    w.run(w.a, "INSERT INTO usage_push_member (organization_id, user_id) "
               "VALUES (CAST(:org AS uuid), CAST(:u AS uuid))", u=ana["id"])
    w.run(w.a, "INSERT INTO usage_forget (organization_id, email) "
               "VALUES (CAST(:org AS uuid), :e)", e=ana["email"].lower())
    w.later()
    await w.purge(ana)
    await w.push()
    assert w.forgets() == [ana["email"].lower()]


@_DB_GATE
async def test_a_purge_between_the_forget_and_the_delete_keeps_the_row(w) -> None:
    w.run(w.a, "INSERT INTO usage_forget (organization_id, email) "
               "VALUES (CAST(:org AS uuid), 'gone@usg.test')")
    w.later()
    w.console.during_forget = lambda: w.run(
        w.a, "UPDATE usage_forget SET created_at = clock_timestamp()") and None
    await w.push()
    assert w.console.paths() == [FORGET] and w.forgets() == ["gone@usg.test"]


# ── A purge at the same time ────────────────────────────────────────────────


@_DB_GATE
async def test_a_purge_during_a_push_in_flight_is_forgotten_by_the_next_run(w) -> None:
    ana, bo = w.member(), w.member()
    w.used(ana)
    w.used(bo)

    async def purge() -> None:
        w.console.during = None
        async with tenant_session(w.a) as db:
            await w.purge_in(db, ana)

    w.console.during = purge
    assert await w.push() is True, "the mark of a person who is gone is no error"
    assert w.held(ana) == [TODAY], "the rows were on the way"
    assert w.marks(bo) == [TODAY]
    assert w.forgets() == [ana["email"].lower()]
    await w.push()
    assert (w.held(ana), w.held(bo)) == ([], [TODAY])
    w.later()
    await w.push()
    assert w.forgets() == []


@_DB_GATE
@pytest.mark.parametrize("restart", [False, True])
async def test_a_push_that_the_console_ends_late_does_not_outlive_the_forget(
    w, only_push, monkeypatch, restart,
) -> None:
    """The jobs of two hours are due in one pass. The push of the first one hangs,
    the purge commits, and the call ends at its limit. The org then waits for the
    next hour. A restart forgets that, so the second job sends the first forget at
    once. Then the Console commits the push."""
    monkeypatch.setattr("acb_auth.console_resolve._USAGE_TIMEOUT_SECONDS", 3.0)
    monkeypatch.setattr(worker, "HANDLER_TIMEOUT", 10.0)
    if restart:
        monkeypatch.setattr(usage_push.Turns, "wait_until", lambda *_a: None)
    ana = w.member()
    w.used(ana)

    async def purge() -> None:
        w.console.during = None
        async with tenant_session(w.a) as db:
            await w.purge_in(db, ana)

    w.console.during, w.console.hung = purge, []
    async with tenant_engine_scope(w.dsn), tenant_session(w.a) as db:
        for hour in (7, 8):
            await queue.enqueue(db, usage_push.KIND, {}, now=NOW, max_attempts=1,
                                dedupe_key=f"usage_push:2026-12-28T0{hour}")
    await _ticks(w, 0)
    assert len(w.console.hung) == 1, "the push hung"
    assert w.console.paths() == ([FORGET] if restart else [])
    assert w.forgets() == [ana["email"].lower()]
    if not restart:
        await _ticks(w, 25)
        assert w.console.paths() == []
        await _ticks(w, 31)  # 09:01, before the job of the hour.
        assert w.console.paths() == [FORGET]
    w.console.finish()
    assert w.held(ana) == [TODAY], "the late push is there again"
    assert w.forgets() == [ana["email"].lower()]
    w.later()
    await _ticks(w, 91, 94)
    assert (w.held(ana), w.forgets()) == ([], [])
    assert w.console.paths() == [FORGET, DAYS, FORGET]


async def _waits(task: asyncio.Task) -> None:
    await asyncio.sleep(0.4)
    assert not task.done(), "it must wait for the lock of the other transaction"


@_DB_GATE
async def test_a_first_send_waits_for_a_purge_and_then_sends_nothing(w) -> None:
    ana = w.member()
    w.used(ana)
    async with tenant_engine_scope(w.dsn):
        async with tenant_session(w.a) as db:
            await usage_push.record_forget(db, ana["id"], ana["email"].lower())
            send = asyncio.create_task(
                usage_push._send_batch(w.a, w.slug(w.a), TODAY, [ana["id"]], TODAY))
            await _waits(send)
            await db.execute(text("DELETE FROM app_user WHERE id = CAST(:u AS uuid)"),
                             {"u": ana["id"]})
        await asyncio.wait_for(send, 10)
    assert w.console.calls == [] and w.forgets() == []


@_DB_GATE
async def test_a_purge_waits_for_a_first_send_and_then_reads_the_evidence(w) -> None:
    ana = w.member()
    w.used(ana)

    async def purge() -> None:
        async with tenant_session(w.a) as db:
            await w.purge_in(db, ana)

    async with tenant_engine_scope(w.dsn):
        async with tenant_session(w.a) as db:
            assert (await db.execute(text(usage_push._SENT_SQL), {
                "ids": [ana["id"]], "today": TODAY})).all()
            task = asyncio.create_task(purge())
            await _waits(task)
        await asyncio.wait_for(task, 20)
    assert w.forgets() == [ana["email"].lower()]


@_DB_GATE
async def test_a_purge_waits_for_the_totals_before_it_locks_the_person(w) -> None:
    """The totals job deletes the rows of a day, and then it needs the person row.
    A purge that held the person row first would make a deadlock."""
    ana = w.member()
    w.used(ana)

    async def purge() -> None:
        async with tenant_session(w.a) as db:
            await usage_push.record_forget(db, ana["id"], ana["email"].lower())

    async with tenant_engine_scope(w.dsn):
        async with tenant_session(w.a) as db:
            await db.execute(text(usage_totals._LOCK_SQL))
            task = asyncio.create_task(purge())
            await _waits(task)
            await db.execute(text("SELECT id FROM app_user WHERE id = CAST(:u AS uuid) "
                                  "FOR KEY SHARE NOWAIT"), {"u": ana["id"]})
        await asyncio.wait_for(task, 10)


@_DB_GATE
async def test_a_person_with_a_forget_that_waits_is_not_sent(w) -> None:
    ana = w.member()
    w.used(ana)
    w.run(w.a, "INSERT INTO usage_forget (organization_id, email) VALUES "
               "(CAST(:org AS uuid), :e)", e=ana["email"].lower())
    async with tenant_engine_scope(w.dsn):
        await usage_push._send_batch(w.a, w.slug(w.a), TODAY, [ana["id"]], TODAY)
    assert w.console.calls == [] and not w.was_sent(ana)


# ── The job ─────────────────────────────────────────────────────────────────


@pytest.fixture
def only_push(monkeypatch):
    """The worker holds the push, its hook, and one job of another kind."""
    ran: list[str] = []

    async def other(_db, _payload) -> None:
        ran.append("other")

    monkeypatch.setattr(worker, "_HANDLERS", {
        usage_push.KIND: worker._HANDLERS[usage_push.KIND],
        "usage_zz_other": worker._Entry(other, "session", effect="own_rows")})
    monkeypatch.setattr(worker, "seed_hooks", [usage_push.seed])
    monkeypatch.setattr(worker, "_SEEDED", {})
    return ran


def _jobs(w: World, org: str | None = None) -> list[tuple]:
    return [(r["dedupe_key"], r["state"], r["attempts"], r["last_error"]) for r in w.run(org or w.a, (
        "SELECT dedupe_key, state, attempts, last_error FROM jobs WHERE kind = 'usage_push' "
        "AND organization_id = CAST(:org AS uuid) "
        "ORDER BY dedupe_key"))]


def _clock_at(minute: float) -> None:
    """Move the clock of the job. The fixture put a patch there and takes it out."""
    usage_push._now = lambda: NOW + timedelta(minutes=minute)


async def _ticks(w: World, *minutes: float, org: str | None = None) -> None:
    async with tenant_engine_scope(w.dsn):
        for m in minutes:
            _clock_at(m)
            await worker.run_org(org or w.a, NOW + timedelta(minutes=m))


@_DB_GATE
async def test_the_worker_pushes_once_an_hour_after_the_totals(w, only_push) -> None:
    ana = w.member()
    w.used(ana)
    await _ticks(w, 0)
    assert _jobs(w) == [("usage_push:2026-12-28T08", "queued", 0, None)]
    await _ticks(w, 2, 15, 29)
    assert _jobs(w) == [("usage_push:2026-12-28T08", "done", 1, None)]
    assert w.held(ana) == [TODAY] and len(w.console.calls) == 1


@_DB_GATE
async def test_a_console_that_is_down_costs_one_try_an_hour_and_blocks_no_other_kind(
    w, only_push,
) -> None:
    ana = w.member()
    w.used(ana)

    def down(_path: str) -> None:
        raise httpx.ConnectError(f"refused {ana['email']}")

    w.console.fault = down
    await _ticks(w, 0)
    async with tenant_engine_scope(w.dsn), tenant_session(w.a) as db:
        await queue.enqueue(db, "usage_zz_other", {}, now=NOW + timedelta(minutes=3))
    await _ticks(w, 3, 5, 16, 29)
    assert only_push == ["other"]
    assert len(w.console.calls) == 1
    assert _jobs(w) == [("usage_push:2026-12-28T08", "failed", 1,
                         "UsagePushFailed: the Console did not take it: ConnectError")]
    w.console.fault = lambda _path: None
    await _ticks(w, 31, 34)
    assert _jobs(w)[1][:2] == ("usage_push:2026-12-28T09", "done")
    assert w.held(ana) == [TODAY]


@_DB_GATE
async def test_a_job_in_the_pause_comes_back_at_its_end(w, only_push) -> None:
    bo, eve = w.member(w.b), w.member(w.b)
    for who in (bo, eve):
        w.used(who)
    w.run(w.b, "INSERT INTO usage_push_member (organization_id, user_id) "
               "VALUES (CAST(:org AS uuid), CAST(:u AS uuid))", u=eve["id"])

    for other in ("one", "two"):
        usage_push._turns.no_answer(other, NOW + timedelta(minutes=2))
    await w.purge(eve)  # A purge in the pause.
    await _ticks(w, 0, 3, 5, org=w.b)
    assert w.console.calls == [] and w.console.reports == []
    assert w.forgets(w.b) == [eve["email"].lower()]
    assert _jobs(w, w.b) == [("usage_push:2026-12-28T08", "done", 1, None),
                             ("usage_push:paused", "queued", 0, None)]
    left = w.run(w.b, "SELECT run_at FROM jobs WHERE dedupe_key = 'usage_push:paused'")[0]["run_at"]
    assert left - NOW == timedelta(minutes=12)
    await _ticks(w, 13, org=w.b)
    assert w.console.paths() == [FORGET, DAYS], "nothing is lost"
    assert w.held(bo) == [TODAY] and _jobs(w, w.b)[1][1] == "done"


@pytest.fixture
def dead_orgs(w):
    """Seven organizations of the box, with a forget that waits in each one."""
    ids = [str(uuid.uuid4()) for _ in range(7)]
    for n, org in enumerate(ids):
        w.run(org, "INSERT INTO organization (id, slug, display_name) "
                   "VALUES (CAST(:org AS uuid), :s, :s)", s=f"usg-dead{n}-{org[:8]}")
        w.run(org, "INSERT INTO usage_forget (organization_id, email) "
                   "VALUES (CAST(:org AS uuid), 'gone@usg.test')")
        w.console.dead.add(w.slug(org))
    yield ids
    for org in ids:
        w.run(org, "DELETE FROM jobs WHERE organization_id = CAST(:org AS uuid)")
        w.run(org, "DELETE FROM organization WHERE id = CAST(:org AS uuid)")


@_DB_GATE
async def test_the_worker_reaches_the_healthy_org_behind_seven_dead_ones(
    w, only_push, dead_orgs, monkeypatch,
) -> None:
    ana = w.member()
    w.used(ana)
    w.run(w.a, "INSERT INTO usage_forget (organization_id, email) "
               "VALUES (CAST(:org AS uuid), 'gone@usg.test')")
    for place in range(8):
        orgs = [*dead_orgs[:place], w.a, *dead_orgs[place:]]

        async def listed(orgs=orgs):
            return orgs

        monkeypatch.setattr(worker, "_orgs", listed)
        monkeypatch.setattr(worker, "_SEEDED", {})
        monkeypatch.setattr(usage_push, "_turns", usage_push.Turns())
        for org in orgs:
            w.run(org, "DELETE FROM jobs WHERE kind = 'usage_push' "
                       "AND organization_id = CAST(:org AS uuid)")
        w.run(w.a, "DELETE FROM usage_push_mark WHERE organization_id = CAST(:org AS uuid)")
        w.console.calls.clear()
        w.console.held.clear()
        async with tenant_engine_scope(w.dsn):
            for m in (0, 3, 14, 25, 36, 47, 58):
                _clock_at(m)
                await worker.run_tick(NOW + timedelta(minutes=m))
        mine = [path for path, body in w.console.calls if body["org_slug"] == w.slug(w.a)]
        assert mine[:2] == [FORGET, DAYS], place
        assert w.held(ana) == [TODAY], place


@_DB_GATE
async def test_one_dead_org_stops_no_other_org(w, only_push) -> None:
    ana, bo = w.member(), w.member(w.b)
    w.used(ana)
    w.used(bo)
    w.console.dead.add(w.slug(w.a))
    await _ticks(w, 0, 3)
    await _ticks(w, 0, 3, org=w.b)
    assert (w.held(ana), w.held(bo)) == ([], [TODAY])


@_DB_GATE
async def test_an_answer_of_the_console_makes_no_pause(w, only_push) -> None:
    ana, bo = w.member(), w.member(w.b)
    w.used(ana)
    w.used(bo)
    for status in (503, 422, 404):
        w.console.fault = lambda _path, s=status: s
        with pytest.raises(usage_push.UsagePushFailed):
            await w.push()
    w.console.fault = lambda _path: None
    await _ticks(w, 0, 3, org=w.b)
    assert w.held(bo) == [TODAY]


@_DB_GATE
async def test_a_console_that_drips_holds_the_worker_for_one_call(w, only_push, monkeypatch) -> None:
    ana = w.member()
    w.used(ana)
    w.used(ana, YESTERDAY)
    monkeypatch.setattr("acb_auth.console_resolve._USAGE_TIMEOUT_SECONDS", 1.0)
    monkeypatch.setattr(worker, "HANDLER_TIMEOUT", 8.0)
    async with drip(monkeypatch):
        await _ticks(w, 0)
        start = time.monotonic()
        await _ticks(w, 3)
        assert time.monotonic() - start < 5
    assert _jobs(w) == [("usage_push:2026-12-28T08", "failed", 1,
                         "UsagePushFailed: the Console did not take it: TimeoutError")]


@_DB_GATE
async def test_a_database_fault_gives_no_value_in_the_error(w, monkeypatch) -> None:
    ana = w.member()
    w.used(ana)
    monkeypatch.setattr(usage_push, "_CHANGED_SQL",
                        f"SELECT CAST('{ana['email']}' AS integer), :first, :last")
    with pytest.raises(usage_push.UsagePushFailed) as caught:
        await w.push()
    assert "@" not in str(caught.value) and caught.value.__suppress_context__


@_DB_GATE
async def test_off_makes_no_job_and_a_forget_that_waits_makes_one(w, only_push, monkeypatch) -> None:
    ana = w.member()
    w.used(ana)
    _flag(monkeypatch, w.b)
    await _ticks(w, 0, 3)
    assert _jobs(w) == [] and w.console.calls == []
    w.run(w.a, "INSERT INTO usage_forget (organization_id, email) VALUES "
               "(CAST(:org AS uuid), 'gone@usg.test')")
    await _ticks(w, 16, 19)
    assert [j[1] for j in _jobs(w)] == ["done"]
    assert w.console.paths() == [FORGET] and w.forgets() == ["gone@usg.test"]
    # The row waits still, so the next hour has a job too.
    w.later()
    await _ticks(w, 31, 34)
    assert w.console.paths() == [FORGET, FORGET] and w.forgets() == []


# ── The retention ───────────────────────────────────────────────────────────


@_DB_GATE
async def test_a_forget_that_waits_a_day_gives_an_error_line_and_goes_after_13_months(
    w, monkeypatch,
) -> None:
    lines: list[tuple] = []
    monkeypatch.setattr(usage_push._log, "error",
                        lambda event, **kw: lines.append((event, kw)), raising=False)

    async def tidy() -> None:
        await w.in_org(w.a, lambda db: usage_push.prune_hook(db, TODAY))

    def wait(email: str, days: float) -> None:
        w.run(w.a, "INSERT INTO usage_forget (organization_id, email, created_at) "
                   "VALUES (CAST(:org AS uuid), :e, :t)", e=email, t=NOW - timedelta(days=days))

    wait("new@usg.test", 0.9)
    await tidy()
    assert lines == []
    wait("late@usg.test", 2)
    wait("old@usg.test", 390)
    wait("gone@usg.test", 400)
    await tidy()
    assert w.forgets() == ["late@usg.test", "new@usg.test", "old@usg.test"]
    assert lines == [("usage_push.forget_waits", {
        "org": w.a, "waiting": 2, "age_hours": 390 * 24})]
    assert "@" not in str(lines)


@_DB_GATE
async def test_the_prune_deletes_old_marks_and_survives_a_fault(w, monkeypatch) -> None:
    ana = w.member()
    w.used(ana)
    await w.push()
    w.run(w.a, "UPDATE usage_push_mark SET day = day - 40")

    async def go(db):
        await usage_push.prune_hook(db, TODAY)
        return (await db.execute(text("SELECT 1"))).scalar()

    monkeypatch.setattr(usage_push, "_LATE_SQL", "SELECT :before FROM usage_nothing")
    assert await w.in_org(w.a, go) == 1
    assert len(w.marks(ana)) == 1
    monkeypatch.undo()
    monkeypatch.setattr(usage_push, "_now", lambda: NOW)
    assert await w.in_org(w.a, go) == 1
    assert w.marks(ana) == []


# ── The tables (R5, R6) ─────────────────────────────────────────────────────

_VALUES = {
    "usage_push_mark": ("user_id, day, digest", f"CAST(:u AS uuid), current_date, '{'a' * 64}'"),
    "usage_push_member": ("user_id", "CAST(:u AS uuid)"),
    "usage_forget": ("email", "CAST(:u AS text) || '@usg.test'"),
    "usage_push_refused": ("day", "current_date"),
}


def _insert(table: str) -> str:
    columns, values = _VALUES[table]
    return f"INSERT INTO {table} (organization_id, {columns}) VALUES (CAST(:o AS uuid), {values})"


@_DB_GATE
@pytest.mark.parametrize("table", TABLES)
def test_another_tenant_reads_no_row_and_writes_no_row(w, table) -> None:
    ana, bo = w.person(), w.person(w.b)
    w.run(w.a, _insert(table), o=w.a, u=ana["id"])
    eng = create_engine(w.ns.app_url, future=True)

    def bound(c, org):
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})

    try:
        with eng.connect() as c:
            assert c.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles "
                                  "WHERE rolname = current_user")).scalar() is False
        for org, rows in ((w.a, 1), (w.b, 0), ("", 0)):
            with eng.begin() as c:
                bound(c, org)
                assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar() == rows
        with eng.begin() as c:
            bound(c, w.b)
            c.execute(text(f"DELETE FROM {table}"))
        assert len(w.run(w.a, f"SELECT 1 AS x FROM {table}")) == 1
        with pytest.raises(DBAPIError, match="row-level security"), eng.begin() as c:
            bound(c, w.b)
            c.execute(text(_insert(table)), {"o": w.a, "u": bo["id"]})
    finally:
        eng.dispose()


@_DB_GATE
@pytest.mark.parametrize(("table", "column", "value"), [
    ("usage_push_mark", "digest", "ana@usg.test"), ("usage_push_mark", "digest", "A" * 64),
    ("usage_forget", "email", "Ana@usg.test"), ("usage_forget", "email", ""),
])
def test_a_value_outside_the_shape_is_refused(w, table, column, value) -> None:
    w.run(w.a, _insert(table), o=w.a, u=w.person()["id"])
    with pytest.raises(DBAPIError, match="check constraint"):
        w.run(w.a, f"UPDATE {table} SET {column} = :v", v=value)


@_DB_GATE
def test_a_deleted_member_takes_the_marks_and_leaves_the_forget(w) -> None:
    ana = w.person()
    for table in TABLES:
        w.run(w.a, _insert(table), o=w.a, u=ana["id"])
    w.run(w.a, "DELETE FROM app_user WHERE id = CAST(:u AS uuid)", u=ana["id"])
    assert [len(w.run(w.a, f"SELECT 1 AS x FROM {t}")) for t in TABLES] == [0, 0, 1, 1]


@_DB_GATE
def test_the_migration_alone_forces_rls_and_a_second_run_changes_nothing(w) -> None:
    """The deploy runner applies the numbered file only, and the fixture applies
    ``generated/04_policies.sql`` on top. So this test runs the file alone."""
    schema = f"usg_push_{uuid.uuid4().hex[:8]}"
    rule = "(organization_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid)"
    sql = MIGRATION.read_text(encoding="utf-8").replace("%", "%%")
    raw = w.ns.admin_engine.raw_connection()
    try:
        raw.driver_connection.autocommit = True
        with raw.cursor() as cur:
            cur.execute(f"CREATE SCHEMA {schema}")
            try:
                cur.execute(f"SET search_path = {schema}")
                cur.execute("CREATE TABLE organization (id uuid PRIMARY KEY)")
                cur.execute("CREATE TABLE app_user (id uuid PRIMARY KEY)")
                seen = []
                for _ in range(2):
                    cur.execute(sql)
                    cur.execute(
                        "SELECT c.oid, p.oid, c.relname, c.relrowsecurity, c.relforcerowsecurity, "
                        "p.polname, p.polcmd, p.polpermissive, p.polroles::text, "
                        "pg_get_expr(p.polqual, p.polrelid), pg_get_expr(p.polwithcheck, p.polrelid) "
                        "FROM pg_class c LEFT JOIN pg_policy p ON p.polrelid = c.oid "
                        "AND p.polname <> 'r8_owner_parity' "
                        "WHERE c.oid = ANY(ARRAY[" + ", ".join(
                            f"to_regclass('{schema}.{t}')::oid" for t in TABLES) + "]) ORDER BY c.relname")
                    seen.append([tuple(r) for r in cur.fetchall()])
                assert seen[0] == seen[1]
                assert [r[2:] for r in seen[0]] == [
                    (t, True, True, f"{t}_tenant_isolation", "*", True, "{0}", rule, rule)
                    for t in sorted(TABLES)]
            finally:
                cur.execute("RESET search_path")
                cur.execute("RESET lock_timeout")
                cur.execute(f"DROP SCHEMA {schema} CASCADE")
    finally:
        raw.driver_connection.autocommit = False
        raw.close()


# ── The real Console ────────────────────────────────────────────────────────

_CONSOLE_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()


_real = [
    pytest.mark.skipif(not _CONSOLE_URL, reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset. R8 needs a real Postgres. A skip is not a pass.")),
    pytest.mark.skipif(importlib.util.find_spec("customer_console.usage_days") is None, reason=(
        "the Console half of USG-3 (customer_console/usage_days.py) is not on this branch")),
]


def _real_console(f):
    for mark in _real:
        f = mark(f)
    return _DB_GATE(f)


class RealConsole:
    """The REAL Console app and its database, in process, with the real clock."""

    def __init__(self, w: Box, monkeypatch, *members: dict) -> None:
        from customer_console import auth
        from customer_console.main import app

        from tests.unit._customer_console_ladder import (
            apply_ladder,
            ensure_deployment,
            mint_deployment_key,
        )

        monkeypatch.setattr(usage_push, "_now", usage_push.queue._now)
        self.slug = f"usg3-{uuid.uuid4().hex[:8]}"
        self.eng = create_engine(_CONSOLE_URL, future=True)
        #: The addresses whose batches get a 422 before the app.
        self.refuse: set[str] = set()
        #: Runs at each call of the box.
        self.during: Callable[[], None] = lambda: None
        with self.eng.begin() as c:
            apply_ladder(c)
            deployment = ensure_deployment(c, label=self.slug)
            key = mint_deployment_key(c, deployment_id=deployment,
                                      capabilities=[auth.SERVE_CAPABILITY])
            org = c.execute(text("INSERT INTO organization (slug, name) VALUES (:s, 'Example') "
                                 "RETURNING id"), {"s": self.slug}).scalar()
            c.execute(text("INSERT INTO org_placement (organization_id, deployment_id) "
                           "VALUES (:o, :d)"), {"o": org, "d": deployment})
            for who in members:
                person = c.execute(text("INSERT INTO user_identity (email) VALUES (:e) "
                                        "RETURNING id"), {"e": who["email"].lower()}).scalar()
                c.execute(text("INSERT INTO org_membership (organization_id, user_identity_id) "
                               "VALUES (:o, :p)"), {"o": org, "p": person})
        monkeypatch.setenv("OPERATOR_USAGE", "1")  # The doors of the Console are off without it.
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", key)
        monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{self.slug}={w.a}")
        get_settings.cache_clear()
        real = httpx.ASGITransport(app=app)

        async def answer(request: httpx.Request) -> httpx.Response:
            self.during()
            if any(address.encode() in request.content for address in self.refuse):
                return httpx.Response(422, json={"detail": "refused"})
            return await real.handle_async_request(request)

        monkeypatch.setattr(
            "acb_auth.console_resolve._new_http_client",
            lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(answer)))

    def held(self) -> list[tuple]:
        with self.eng.connect() as c:
            return [tuple(r) for r in c.execute(text(
                "SELECT lower(i.email::text), d.day, d.kind, d.key, d.count, d.minutes "
                "FROM usage_person_day d JOIN user_identity i ON i.id = d.user_identity_id "
                "JOIN organization o ON o.id = d.organization_id WHERE o.slug = :s "
                "ORDER BY 1, 2, 3, 4"), {"s": self.slug})]

    def measured(self) -> list[date]:
        with self.eng.connect() as c:
            return [r[0] for r in c.execute(text(
                "SELECT r.day FROM usage_report r JOIN organization o "
                "ON o.id = r.organization_id WHERE o.slug = :s ORDER BY 1"), {"s": self.slug})]

    def people(self, day: date) -> int | None:
        """The people of *day* on the page, for a customer with a first measured day. None when nobody measured the day."""
        from customer_console import usage_days

        with self.eng.connect() as c:
            org = c.execute(text("SELECT id FROM organization WHERE slug = :s"),
                            {"s": self.slug}).scalar()
            use = usage_days.active_use(c, org_id=str(org), first=day, last=day)
        return next((d["people"] for d in use["days"] if d["day"] == day), None)


@_real_console
async def test_the_real_console_and_the_box_agree(w, monkeypatch) -> None:
    """The box pushes, clears and forgets on the REAL Console app and its database."""
    ana, bo, gone = w.person(), w.person(), w.person()
    real = RealConsole(w, monkeypatch, ana, bo)
    slug, held, measured = real.slug, real.held, real.measured
    now = usage_push._now()
    today = usage_push.window(now)[1]
    try:
        assert await w.push(now=now) is True  # No use at all: the box reports in.
        assert measured() == [today] and held() == []
        async with tenant_engine_scope(w.dsn):
            await console_resolve.push_usage_days_on_console(
                org_slug=slug, day=today, people=[], not_measured=True)
        assert measured() == [], "the Console takes the mark of the day away"
        for who in (ana, bo, gone):
            w.used(who, today)
        assert await w.push(w.a, now) is True
        both = [(who["email"].lower(), today, "module", "crm", 1, 5) for who in (ana, bo)]
        assert held() == sorted(both) and measured() == [today]
        assert (w.marks(ana), w.marks(gone)) == ([today], [])
        w.run(w.a, "DELETE FROM usage_day WHERE user_id = CAST(:u AS uuid)", u=bo["id"])
        await w.push(now=now)
        assert held() == both[:1]
        await w.purge(ana)
        await w.push(now=now)
        assert held() == [] and w.forgets() == [ana["email"].lower()]
        w.later()  # The door takes the same forget again.
        await w.push(now=now)
        assert held() == [] and w.forgets() == []
    finally:
        real.eng.dispose()


async def _tries(w: Box, now) -> None:
    """One run. A part that stays refused fails it, and that is no fault here."""
    try:
        await w.push(now=now)
    except usage_push.UsagePushFailed as exc:
        assert "refused" in str(exc)


@_real_console
@pytest.mark.parametrize("end", ["accepted", "forgotten", "dropped"])
@pytest.mark.parametrize("first", ["dropped", "staff", "split", "cleared"])
async def test_a_200_that_stores_nobody_never_makes_a_refused_day_read_0(
    w, monkeypatch, first, end,
) -> None:
    """Bo used the product, and the Console refuses bo. Ana is accepted on the same
    day, and nothing of ana is stored. The day reads None until bo is accepted."""
    ana, bo = w.person(), w.person()
    real = RealConsole(w, monkeypatch, *([] if first in ("dropped", "split") else [ana]),
                       *([] if end == "dropped" else [bo]))
    now = usage_push._now()
    today = usage_push.window(now)[1]
    day = today - timedelta(days=1)
    try:
        assert await w.push(now=now) is True  # So the read has a first measured day.
        if first == "staff":
            with real.eng.begin() as c:
                c.execute(text("INSERT INTO operator (email, role) VALUES (:e, 'viewer')"),
                          {"e": ana["email"].lower()})
        if first == "cleared":
            w.used(ana, day)
            await _tries(w, now)
            assert real.people(day) == 1
        real.refuse = {bo["email"].lower()}
        w.used(bo, day)
        if first != "split":
            await _tries(w, now)
            assert real.people(day) == (1 if first == "cleared" else None)
        if first == "cleared":
            w.run(w.a, "DELETE FROM usage_day WHERE user_id = CAST(:u AS uuid)", u=ana["id"])
        else:
            w.used(ana, day)
        for _ in range(3):  # The later runs of the day are quiet.
            await _tries(w, now)
            assert real.people(day) is None and day not in real.measured()
        real.refuse = set()
        if end == "forgotten":
            await w.purge(bo)
        else:
            w.used(bo, day, "tasks")
        for _ in range(2):
            await _tries(w, now)
            # Bo was active. With bo gone and nobody counted, 0 would be false.
            assert real.people(day) == (1 if end == "accepted" else None)
        assert w.run(w.a, "SELECT day FROM usage_push_refused") == [{"day": day}]
    finally:
        with real.eng.begin() as c:
            c.execute(text("DELETE FROM operator WHERE email = :e"), {"e": ana["email"].lower()})
        real.eng.dispose()


def _staff(real: RealConsole, who: dict) -> None:
    with real.eng.begin() as c:
        c.execute(text("INSERT INTO operator (email, role) VALUES (:e, 'viewer')"),
                  {"e": who["email"].lower()})


def _no_staff(real: RealConsole, who: dict) -> None:
    with real.eng.begin() as c:
        c.execute(text("DELETE FROM operator WHERE email = :e"), {"e": who["email"].lower()})
    real.eng.dispose()


@_real_console
async def test_the_rows_of_our_staff_do_not_measure_a_refused_day(w, monkeypatch) -> None:
    """The Console takes the rows of a staff person and stores nobody."""
    ana, bo = w.person(), w.person()
    real = RealConsole(w, monkeypatch, ana, bo)
    now = usage_push._now()
    today = usage_push.window(now)[1]
    day = today - timedelta(days=1)
    _staff(real, ana)
    try:
        await w.push(now=now)
        real.refuse = {bo["email"].lower()}
        w.used(ana, day)
        w.used(bo, day)
        await _tries(w, now)
        assert real.people(day) is None
        real.refuse = set()
        await w.purge(bo)
        for key in ("tasks", "projects"):
            w.used(ana, day, key)
            await _tries(w, now)
            assert real.people(day) is None
    finally:
        _no_staff(real, ana)


@_real_console
async def test_a_counted_person_who_becomes_staff_leaves_no_0_on_a_refused_day(
    w, monkeypatch,
) -> None:
    ana, bo, cy = w.person(), w.person(), w.person()
    real = RealConsole(w, monkeypatch, ana, bo, cy)
    now = usage_push._now()
    today = usage_push.window(now)[1]
    day = today - timedelta(days=1)
    try:
        real.refuse = {bo["email"].lower()}
        w.used(cy, today - timedelta(days=2))
        for who in (ana, bo):
            w.used(who, day)
        await _tries(w, now)
        assert real.people(day) == 1, "a refused day with a counted person shows the number"
        _staff(real, ana)
        w.used(cy, today)
        await _tries(w, now)
        assert (real.people(day), real.people(today)) == (None, 1)
    finally:
        _no_staff(real, ana)


@_real_console
async def test_a_report_of_a_day_whose_split_did_not_end_gives_no_0(w, monkeypatch) -> None:
    first, bo = sorted((w.person() for _ in range(2)), key=lambda who: who["id"])
    real = RealConsole(w, monkeypatch, bo)  # The Console drops the first one.
    now = usage_push._now()
    today = usage_push.window(now)[1]
    clock, calls = [1000.0], []
    monkeypatch.setattr(usage_push, "_clock", SimpleNamespace(monotonic=lambda: clock[0]))

    def during() -> None:
        calls.append(1)
        clock[0] += 21 if len(calls) == 2 else 0

    try:
        w.used(bo, today - timedelta(days=1))
        await w.push(now=now)
        w.used(first, today)
        w.used(bo, today)
        real.during, real.refuse = during, {bo["email"].lower()}
        assert await w.push(now=now) is False
        assert real.people(today) is None
        async with tenant_engine_scope(w.dsn):
            await console_resolve.push_usage_days_on_console(
                org_slug=real.slug, day=today, people=[])
        assert real.people(today) is None and today not in real.measured()
    finally:
        real.eng.dispose()


@_real_console
async def test_the_split_of_a_slow_console_ends_after_a_few_runs(w, monkeypatch) -> None:
    """The bad person is the first of 500, and each call takes 3 s."""
    people = [{"id": r["id"], "email": r["email"], "org": w.a} for r in w.run(w.a, (
        "INSERT INTO app_user (email, display_name, role, status, organization_id) "
        "SELECT 's' || g || :tag || '@usg.test', 'x', 'employee', 'active', CAST(:org AS uuid) "
        "FROM generate_series(1, 500) g RETURNING CAST(id AS text) AS id, email"),
        tag=f"-{uuid.uuid4().hex[:8]}")]
    people.sort(key=lambda who: who["id"])
    real = RealConsole(w, monkeypatch, *people)
    now = usage_push._now()
    today = usage_push.window(now)[1]
    clock = [1000.0]
    monkeypatch.setattr(usage_push, "_clock", SimpleNamespace(monotonic=lambda: clock[0]))

    def during() -> None:
        clock[0] += 3

    try:
        w.run(w.a, (
            "INSERT INTO usage_day (organization_id, user_id, day, kind, key, count, minutes) "
            "SELECT organization_id, id, :d, 'module', 'crm', 1, 5 FROM app_user "
            "WHERE organization_id = CAST(:org AS uuid) AND id = ANY(CAST(:ids AS uuid[]))"),
            d=today, ids=[who["id"] for who in people])
        real.during, real.refuse = during, {people[0]["email"].lower()}
        shown = []
        for _ in range(4):
            await _tries(w, now)
            shown.append(real.people(today))
        assert shown == sorted(shown) and shown[0] >= 250 and shown[-1] == 499
        assert await w.push(now=now) is True
    finally:
        real.eng.dispose()


@_real_console
async def test_the_console_keeps_the_count_of_a_day_with_a_total(w, monkeypatch) -> None:
    """The box says ``not_measured`` after each send of a refused day. A day with an
    accepted person keeps its count, also after the forget of that person."""
    ana, bo = w.person(), w.person()
    real = RealConsole(w, monkeypatch, ana, bo)
    now = usage_push._now()
    today = usage_push.window(now)[1]
    try:
        real.refuse = {bo["email"].lower()}
        for who in (ana, bo):
            w.used(who, today)
        await _tries(w, now)
        assert real.people(today) == 1
        assert w.run(w.a, "SELECT told FROM usage_push_refused") == [{"told": True}]
        await w.purge(ana)
        w.used(bo, today, "tasks")
        await _tries(w, now)
        assert real.held() == [] and real.people(today) == 1
    finally:
        real.eng.dispose()


@_DB_GATE
async def test_a_drop_of_a_refused_person_keeps_the_days_open_and_loses_nothing(w) -> None:
    bo = w.member()
    days = [TODAY - timedelta(days=n) for n in range(3)]
    for day in days:
        w.used(bo, day)
    w.console.refuse = lambda _body: True
    with pytest.raises(usage_push.UsagePushFailed):
        await w.push()
    w.console.refuse = lambda _body: False
    w.console.members[w.slug(w.a)].clear()
    w.console.today = TODAY + timedelta(days=1)
    await w.push(now=NOW + timedelta(days=1))
    assert {day for _s, day in w.console.measured} == {w.console.today}
    w.console.members[w.slug(w.a)].add(bo["email"].lower())
    w.console.today = TODAY + timedelta(days=2)
    await w.push(now=NOW + timedelta(days=2))
    assert w.held(bo) == sorted(days)
    assert {day for _s, day in w.console.measured} == {
        *days, *(TODAY + timedelta(days=n) for n in (1, 2))}


@_DB_GATE
@pytest.mark.parametrize("day", [TODAY, YESTERDAY])
async def test_a_purge_of_the_one_active_person_who_was_refused_gives_no_0(w, day) -> None:
    """Also today: no later quiet run reports the day."""
    bo, slug = w.member(), w.slug(w.a)
    w.used(bo, day)
    w.console.refuse = lambda _body: True
    with pytest.raises(usage_push.UsagePushFailed):
        await w.push()
    await w.purge(bo)
    for _ in range(3):
        assert await w.push() is True
        assert (slug, day) not in w.console.measured
    # Somebody else of the day is counted, so the day has a number.
    w.console.refuse = lambda _body: False
    w.used(w.member(), day)
    await w.push()
    assert (slug, day) in w.console.measured
    assert w.run(w.a, "SELECT day, told FROM usage_push_refused") == [{"day": day, "told": True}]


def _pair(w: Box) -> tuple[dict, dict]:
    """Two people in the order of a batch. The Console drops the first one."""
    first, second = sorted((w.person() for _ in range(2)), key=lambda who: who["id"])
    w.console.members[w.slug(w.a)].add(second["email"].lower())
    return first, second


@_DB_GATE
@pytest.mark.parametrize("late", [21.0, 29.9])
async def test_a_run_whose_time_ends_in_a_split_says_that_the_day_is_refused(w, monkeypatch, late) -> None:
    """The first half gets a 200 that stores nobody. Then the time is over, and the
    second half waits. An older day waits too, and gets no call."""
    clock = [1000.0]
    monkeypatch.setattr(usage_push, "_clock", SimpleNamespace(monotonic=lambda: clock[0]))
    slug, (gone, bo) = w.slug(w.a), _pair(w)
    for who in (gone, bo):
        w.used(who)
    w.used(bo, YESTERDAY)
    w.console.refuse = lambda body: len(body["people"]) > 1

    async def during() -> None:
        if len(w.console.calls) == 2:
            clock[0] += late

    w.console.during = during
    assert await w.push() is False
    assert [len(b["people"]) for _p, b in w.console.calls] == [2, 1]
    assert w.console.unmeasured == [(slug, TODAY.isoformat())] and w.console.measured == set()
    await w.push()  # The next run counts bo, and the day is measured.
    assert w.held(bo) == [YESTERDAY, TODAY]
    assert w.console.measured == {(slug, TODAY), (slug, YESTERDAY)}


@_DB_GATE
@pytest.mark.parametrize("n", [2, 4])
async def test_a_purge_in_a_split_leaves_no_0(w, n) -> None:
    """The batch is refused, and the one member is purged before that half goes. With
    4 people the half still goes, and the Console drops the other person of it."""
    people = sorted((w.person() for _ in range(n)), key=lambda who: who["id"])
    bo = people[n // 2]
    w.console.members[w.slug(w.a)].add(bo["email"].lower())
    for who in people:
        w.used(who)
    w.console.refuse = lambda body: len(body["people"]) == n

    async def during() -> None:
        if len(w.console.calls) == 2:
            async with tenant_session(w.a) as db:
                await w.purge_in(db, bo)
        if len(w.console.calls) == 3:  # A process that is killed here loses nothing.
            during_call.extend(w.run(w.a, "SELECT day, told FROM usage_push_refused"))
            raise httpx.ReadTimeout("no answer")

    during_call: list[dict] = []
    w.console.during = during
    if n == 4:
        with pytest.raises(usage_push.UsagePushFailed):
            await w.push()
        assert during_call == [{"day": TODAY, "told": False}]
    for _ in range(2):
        assert await w.push() is True
        assert w.console.measured == set()
    assert w.console.unmeasured == [(w.slug(w.a), TODAY.isoformat())]


@_DB_GATE
async def test_a_call_that_fails_in_a_split_leaves_no_day_at_0_after_the_next_run(w) -> None:
    """The second half fails in each run, so the run never comes to its end."""
    (gone, bo) = _pair(w)
    for who in (gone, bo):
        w.used(who)

    def refuse(body: dict) -> bool:
        alone = [p["email"] for p in body["people"]] == [bo["email"].lower()]
        w.console.refusal = 503 if alone else 422
        return alone or len(body["people"]) > 1

    w.console.refuse = refuse
    for _ in range(2):
        with pytest.raises(usage_push.UsagePushFailed, match="HTTP 503"):
            await w.push()
    assert w.console.measured == set()
    assert w.console.unmeasured == [(w.slug(w.a), TODAY.isoformat())]
