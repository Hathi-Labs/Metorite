"""WS-58 MD-1a, R8: GET /shell/feed on a REAL Postgres (``my_day_feed.md``
MD-1a, done-when 8).

The feed adds no SQL of its own. It calls each app's own authorized read:
the needs providers, then the Calendar reads ``day_summary``,
``get_user_settings``, ``my_calendar`` and ``get_me``. So this runs the WHOLE
route, with each app's real SQL, on the phase-4-promoted catalog of
``test_h3_rls_promotion_rehearsal.py``. It connects as the NON-privileged
role with RLS forced (``_as_member``), as ``test_shell_needs_r8.py`` does.

Three members of ONE organization:

* **ME** has an overdue task with a block that starts in 20 minutes, and a
  second block that overlaps it. That is the fold seed of §4.5: one card,
  with ``block_soon`` and ``block_overlap`` folded into the overdue card.
* **OTHER** has blocks of their own, at times that would make each Calendar
  kind fire for ME: a block in 10 minutes, an overlap, and a day planned
  past its capacity. OTHER also put a block of their own on ME's task, so a
  read that joined the wrong overlay row would show OTHER's time on ME's
  card. None of it reaches ME's cards.
* **PLANLESS** has no block today, and shares a task with OTHER that OTHER
  blocked for today. PLANLESS still gets ``no_plan_yet``, and no
  ``block_soon`` for the shared task.

Each source the member holds must read ``ok``. A provider that FAILED also
gives no card, so an empty answer alone would pass on a broken build.

LOOP-4a: a mute that the member saves changes the next answer, with the
learned path on, and the needs view stays the same
(``TestAMuteChangesTheFeedAndNotTheBell``).

ORG-USAGE-4a: the weekly usage card of an admin runs its real report SQL
through the route, and a manager or an org off the flag gets no card
(``TestTheUsageCardOnARealDatabase``).

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from gateway.routes.shell import feed
from gateway.routes.shell import needs as shell
from sqlalchemy import text

# The catalog, the app role and the binding, shared rather than copied.
# Fixtures are used by name, so the import is load-bearing.
from tests.unit.test_email_keep_separate import (  # noqa: F401
    _DB_GATE,
    _as_member,
    app_engine,
    promoted,
)
from tests.unit.test_shell_feed import _a_daytime_zone
from tests.unit.test_shell_needs_r8 import NOW, _Frozen, _project, _task

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ME = f"feed-me-{TAG}@md1.test"
OTHER = f"feed-other-{TAG}@md1.test"
PLANLESS = f"feed-planless-{TAG}@md1.test"
@pytest.fixture(autouse=True)
def _one_instant(monkeypatch):
    """The route's clocks read ``NOW``, the R8 needs suite's one instant,
    which every seed below reads too: the feed's clock (``shell._now``) and
    the lens read's "today" (``personal.datetime``), as that suite does."""
    from gateway.routes.projects import personal

    monkeypatch.setattr(shell, "_now", lambda: NOW)
    monkeypatch.setattr(personal, "datetime", _Frozen)


#: The sources of a member with Projects, Email and the Calendar pane.
#: WS-66 RM-2b: `reminders` is a needs source, absent while the flag is off.
SOURCES = {"tasks": "ok", "projects": "ok", "email": "ok", "reminders": "absent", "studio": "absent",
           "studio_timers": "absent", "crm_forms": "absent", "providers": "absent",
           "approvals": "absent", "calendar": "ok",
           "integrations": "absent", "studio_connections": "absent", "mcp_health": "absent",
           "whatsapp_numbers": "absent", "whatsapp_invite": "absent",
           "own_mailboxes": "absent", "own_calendars": "absent", "own_agents": "absent"}


def _member(email: str) -> UserContext:
    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=EffectiveAccess(role_granted=frozenset(
            {"feature:projects", "feature:email", "feature:tasks"})),
    )


def _block(c, *, org: str, task: str, email: str, start: datetime, minutes: int) -> None:
    """One member's block on one task: their own overlay row (D53.7)."""
    c.execute(text(
        "INSERT INTO pm_task_personal (task_id, member_email, scheduled_start, "
        "scheduled_end, organization_id) VALUES (CAST(:t AS uuid), :e, :s, :end, "
        "CAST(:o AS uuid))"),
        {"t": task, "e": email, "s": start, "end": start + timedelta(minutes=minutes),
         "o": org})


def _assign(c, *, org: str, task: str, email: str) -> None:
    c.execute(text(
        "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, "
        "organization_id) VALUES (CAST(:t AS uuid), :a, :by, CAST(:o AS uuid))"),
        {"t": task, "a": email, "by": ME, "o": org})


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    """The rows, seeded as the superuser, so the route's reads are the first
    the app role makes. Each member's day runs 01:00 to 23:00 in a zone
    where it is daytime now, so the blocks stay on the member's today."""
    p = promoted
    org = p.org_b
    zone = _a_daytime_zone(NOW)
    now = NOW
    ids: dict[str, str] = {"zone": zone}
    with p.admin_engine.begin() as c:
        for email, capacity in ((ME, 360), (OTHER, 30), (PLANLESS, 360)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, "
                "organization_id) VALUES (:e, :e, 'employee', 'active', "
                "CAST(:o AS uuid))"), {"e": email, "o": org})
            c.execute(text(
                "INSERT INTO user_settings (user_id, timezone, day_start_hour, "
                "day_end_hour, daily_capacity_mins, organization_id) VALUES "
                "(:e, :z, 1, 23, :cap, CAST(:o AS uuid))"),
                {"e": email, "z": zone, "cap": capacity, "o": org})
        # PLANLESS works every day, so `no_plan_yet` does not hang on the
        # weekday of the run. The People app's own self read reads this. The
        # directory row exists already: the app_user insert made it.
        made = c.execute(text(
            "UPDATE people SET working_hours = CAST(:wh AS jsonb) "
            "WHERE lower(email) = :e AND organization_id = CAST(:o AS uuid)"),
            {"e": PLANLESS, "o": org, "wh": json.dumps({"days": [1, 2, 3, 4, 5, 6, 7]})})
        assert made.rowcount == 1, "no directory row for PLANLESS"

        project, lane = _project(c, org=org, name=f"Feed {TAG}", grant_org=True)

        def task(title: str, number: int, *, due: datetime | None, assignee: str) -> str:
            return _task(c, org=org, project=project, lane=lane, title=title,
                         due=due, assignee=assignee, number=number)

        ids["late"] = task("Ship the bracket", 1, due=now - timedelta(days=2), assignee=ME)
        ids["draw"] = task("Draw the housing", 2, due=None, assignee=ME)
        _block(c, org=org, task=ids["late"], email=ME, start=now + timedelta(minutes=20),
               minutes=60)
        _block(c, org=org, task=ids["draw"], email=ME, start=now + timedelta(minutes=50),
               minutes=60)
        ids["me_start"] = (now + timedelta(minutes=20)).isoformat()

        ids["theirs_a"] = task("Their private block", 3, due=None, assignee=OTHER)
        ids["theirs_b"] = task("Their other block", 4, due=None, assignee=OTHER)
        _block(c, org=org, task=ids["theirs_a"], email=OTHER,
               start=now + timedelta(minutes=10), minutes=60)
        _block(c, org=org, task=ids["theirs_b"], email=OTHER,
               start=now + timedelta(minutes=30), minutes=60)
        # OTHER's own block on ME's task, at another time.
        _block(c, org=org, task=ids["late"], email=OTHER, start=now + timedelta(minutes=5),
               minutes=20)

        ids["shared"] = task("Their shared work", 5, due=None, assignee=PLANLESS)
        _assign(c, org=org, task=ids["shared"], email=OTHER)
        _block(c, org=org, task=ids["shared"], email=OTHER,
               start=now + timedelta(minutes=15), minutes=30)
    return ids


async def _feed(p, monkeypatch, user: UserContext) -> dict:
    # Room for a cold database. The `sources` check proves each provider ran.
    monkeypatch.setattr(shell, "PROVIDER_TIMEOUT_S", 30.0)
    monkeypatch.setattr(shell, "TOTAL_BUDGET_S", 90.0)
    monkeypatch.setattr(shell, "MAILBOX_TIMEOUT_S", 30.0)
    monkeypatch.setattr(feed, "FEED_PROVIDER_TIMEOUT_S", 30.0)
    monkeypatch.setattr(feed, "FEED_BUDGET_S", 90.0)
    async with _as_member(p, p.org_b):
        return await feed.shell_feed(limit=80, user=user)


def _card(answer: dict, signal_id: str) -> dict:
    found = [c for c in answer["cards"] if c["signal_id"] == signal_id]
    assert len(found) == 1, (signal_id, [c["signal_id"] for c in answer["cards"]])
    return found[0]


def _today(seeded) -> str:
    return NOW.astimezone(ZoneInfo(seeded["zone"])).date().isoformat()


class TestTheFeedOnARealDatabase:
    async def test_the_fold_seed_is_one_card(self, promoted, seeded, monkeypatch):  # noqa: F811
        answer = await _feed(promoted, monkeypatch, _member(ME))
        assert answer["sources"] == SOURCES
        late = _card(answer, f"tasks:{seeded['late']}")
        assert late["kind"] == "overdue"
        assert sorted(late["folded"]) == ["block_overlap", "block_soon"]
        assert late["facts"]["overlaps"] == ["Draw the housing"]
        assert late["facts"]["days_late"] == 2
        assert [a["id"] for a in late["acts"]][:1] == ["done"]
        # The needs view holds the same task, under its needs id.
        assert f"tasks:{seeded['late']}" in [i["id"] for i in answer["needs"]["items"]]

    async def test_my_card_carries_my_block_not_anothers_on_the_same_task(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        answer = await _feed(promoted, monkeypatch, _member(ME))
        assert answer["sources"] == SOURCES
        late = _card(answer, f"tasks:{seeded['late']}")
        assert datetime.fromisoformat(late["facts"]["block_start"]) == \
            datetime.fromisoformat(seeded["me_start"])

    async def test_another_members_blocks_reach_no_card(self, promoted, seeded, monkeypatch):  # noqa: F811
        answer = await _feed(promoted, monkeypatch, _member(ME))
        assert answer["sources"] == SOURCES
        got = json.dumps(answer["cards"], default=str)
        for key in ("theirs_a", "theirs_b", "shared"):
            assert seeded[key] not in got, key
        assert "Their" not in got
        # block_soon: only my own block, folded into my overdue card.
        soon = [c["signal_id"] for c in answer["cards"]
                if c["kind"] == "block_soon" or "block_soon" in c["folded"]]
        assert soon == [f"tasks:{seeded['late']}"]
        # day_overbooked: OTHER is past capacity, and I am not.
        assert not [c for c in answer["cards"] if c["kind"] == "day_overbooked"]
        # block_overlap: only my own pair.
        overlap = [c for c in answer["cards"]
                   if c["kind"] == "block_overlap" or "block_overlap" in c["folded"]]
        assert [c["signal_id"] for c in overlap] == [f"tasks:{seeded['late']}"]

    async def test_no_plan_yet_reads_my_blocks_not_a_colleagues(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        answer = await _feed(promoted, monkeypatch, _member(PLANLESS))
        assert answer["sources"] == SOURCES
        day = _card(answer, f"calendar:{_today(seeded)}")
        assert (day["kind"], day["group"], day["app"]) == ("no_plan_yet", "needs_you",
                                                           "calendar")
        got = json.dumps(answer["cards"], default=str)
        assert seeded["shared"] not in got  # OTHER's block on our shared task

    async def test_the_other_member_sees_their_own_blocks(
        self, promoted, seeded, monkeypatch,  # noqa: F811
    ):
        # Non-vacuity: the blocks held out above are real, and their owner
        # reads them.
        answer = await _feed(promoted, monkeypatch, _member(OTHER))
        assert answer["sources"] == SOURCES
        ids = [c["signal_id"] for c in answer["cards"]]
        assert f"tasks:{seeded['theirs_a']}" in ids
        day = _card(answer, f"calendar:{_today(seeded)}")
        assert day["kind"] == "day_overbooked"

    async def test_the_needs_view_is_the_needs_route(self, promoted, seeded, monkeypatch):  # noqa: F811
        answer = await _feed(promoted, monkeypatch, _member(ME))
        async with _as_member(promoted, promoted.org_b):
            alone = await shell.shell_needs(limit=shell.DEFAULT_LIMIT, user=_member(ME))
        assert answer["needs"] == alone
        assert set(alone["sources"]) == {"tasks", "projects", "email", "studio", "reminders",
                                      "studio_timers", "crm_forms", "approvals", "providers",
                                      "integrations", "studio_connections", "mcp_health",
                                      "whatsapp_numbers", "whatsapp_invite", "own_mailboxes", "own_calendars", "own_agents"}


def _in_org(email: str, org: str) -> UserContext:
    """A member whose session names the org, as the gateway's session does."""
    return UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=org,
        access=EffectiveAccess(role_granted=frozenset(
            {"feature:projects", "feature:email", "feature:tasks"})),
    )


class TestAMuteChangesTheFeedAndNotTheBell:
    """WS-58 LOOP-4a done-when (``proactive_loop.md`` §7.2 P3 to P5, §10). The
    member saves a mute through ``PUT /shell/feed/prefs``, with its real SQL.
    The next feed read, with ``MY_DAY_LEARN_ORGS`` naming the org, reads the
    mute and the counts through their real SQL as the app role. A kind that
    is not a needs kind leaves the feed. A muted needs kind goes to Later.
    The needs view does not change by one item.

    Mutations, each killed here: a join that ignores the stored mutes, a
    muted needs card that leaves, and a mute that reaches the needs view."""

    @pytest.fixture
    def learning(self, promoted, seeded, monkeypatch):  # noqa: F811
        from acb_common import tenant_redis
        from acb_common.settings import get_settings
        from acb_common.tenant_redis import TenantRedis
        from gateway.routes.shell import state

        from tests.unit.test_feed_decide import FakeRedis

        p = promoted
        monkeypatch.setattr(tenant_redis, "get_tenant_redis",
                            lambda **_: TenantRedis(FakeRedis()))
        monkeypatch.setattr(get_settings(), "my_day_learn_orgs", p.org_b)
        monkeypatch.setattr(state, "LEARN_TIMEOUT_S", 30.0)  # room for a cold database
        yield
        with p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE user_settings SET my_day_prefs = NULL WHERE user_id IN (:a, :b) "
                "AND organization_id = CAST(:o AS uuid)"), {"a": ME, "b": OTHER, "o": p.org_b})

    @staticmethod
    async def _mute(p, user: UserContext, kinds: list[str]) -> dict:
        from gateway.routes.shell import prefs

        async with _as_member(p, p.org_b):
            return await prefs.put_feed_prefs(body={"key": "mutes", "value": kinds},
                                              user=user)

    async def test_a_muted_kind_leaves_the_feed_and_the_bell_stays(
            self, promoted, seeded, monkeypatch, learning):  # noqa: F811
        p = promoted
        user = _in_org(OTHER, p.org_b)
        day_id = f"calendar:{_today(seeded)}"
        before = await _feed(p, monkeypatch, user)
        assert "failed" not in before["sources"].values()
        assert _card(before, day_id)["kind"] == "day_overbooked"  # non-vacuity
        assert await self._mute(p, user, ["day_overbooked"]) == {"mutes": ["day_overbooked"]}
        after = await _feed(p, monkeypatch, user)
        assert after["sources"] == before["sources"]
        assert day_id not in [c["signal_id"] for c in after["cards"]]
        assert [c["signal_id"] for c in after["cards"]] == [
            c["signal_id"] for c in before["cards"] if c["signal_id"] != day_id]
        assert after["needs"] == before["needs"]

    async def test_a_muted_needs_kind_goes_to_later_and_the_bell_stays(
            self, promoted, seeded, monkeypatch, learning):  # noqa: F811
        p = promoted
        user = _in_org(ME, p.org_b)
        late = f"tasks:{seeded['late']}"
        before = await _feed(p, monkeypatch, user)
        assert "failed" not in before["sources"].values()
        assert _card(before, late)["group"] != "later"  # non-vacuity
        await self._mute(p, user, ["overdue"])
        after = await _feed(p, monkeypatch, user)
        assert after["sources"] == before["sources"]
        assert _card(after, late)["group"] == "later"
        assert sorted(c["signal_id"] for c in after["cards"]) == sorted(
            c["signal_id"] for c in before["cards"])
        assert after["needs"] == before["needs"]
        assert late in [i["id"] for i in after["needs"]["items"]]


class TestTheUsageCardOnARealDatabase:
    """ORG-USAGE-4a (``launch_surface.md`` §12.8, done-when (a), (b) and (c)).

    The whole route runs as the app role, with RLS forced. The provider reads
    the report through ``usage.company_report``, so ``_report`` runs its real
    SQL on the seeded org. Only the Console hop is a stub, because the Console
    is another plane with its own R8 suites. The member holds Chat and the
    admin grants only, so ``org_usage`` is the one source that runs.

    The clock is the feed's one clock, set to the Monday after ``NOW``, at
    10:00 in India. ME asks one question in the week before it, so the card
    counts ME as a member who used the app. Mutations: drop the
    ``permission`` of the row, and the manager case fails. Read the rows of
    the report into the title, and the name case fails."""

    @staticmethod
    def _monday() -> datetime:
        india = ZoneInfo("Asia/Kolkata")
        today = NOW.astimezone(india).date()
        monday = today + timedelta(days=(7 - today.isoweekday()) % 7 + 1)
        return datetime(monday.year, monday.month, monday.day, 10, tzinfo=india)

    @pytest.fixture
    def usage_world(self, promoted, seeded, monkeypatch):  # noqa: F811
        from acb_common.settings import get_settings
        from gateway.routes.admin import usage

        p = promoted
        monday = self._monday()
        sid = f"usage-card-{TAG}"
        with p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO chat_session (id, user_id, organization_id) "
                "VALUES (:i, :u, CAST(:o AS uuid))"), {"i": sid, "u": ME, "o": p.org_b})
            at = monday - timedelta(days=3)
            c.execute(text(
                "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
                "created_at, author_email, author_kind, member_typed, organization_id) "
                "VALUES (:i, :s, 'user', 'never shown', :ts, :at, :a, 'human', true, "
                "CAST(:o AS uuid))"),
                {"i": uuid.uuid4().hex, "s": sid, "ts": int(at.timestamp() * 1000),
                 "at": at, "a": ME, "o": p.org_b})
        calls: list[tuple] = []

        async def console(door, *, actor_email, scope=None, window=None):
            calls.append((door, actor_email, window))
            return 200, {"rows": [{"member": ME, "credits": "1.5"}], "windowDays": 7}

        monkeypatch.setattr(usage, "billing_read_on_console", console)
        monkeypatch.setattr(usage, "is_wired", lambda: True)
        monkeypatch.setattr(get_settings(), "member_usage_orgs", p.org_b, raising=False)
        monkeypatch.setattr(get_settings(), "my_day_providers", "org_usage")
        monkeypatch.setattr(shell, "_now", lambda: monday)
        yield SimpleNamespace(monday=monday, calls=calls)
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM chat_session WHERE id = :i"), {"i": sid})

    @staticmethod
    def _holder(org: str, *grants: str) -> UserContext:
        return UserContext(email=ME, role=UserRole.EMPLOYEE, organization_id=org,
                           access=EffectiveAccess(role_granted=frozenset(
                               {"feature:chat", *grants})))

    async def test_an_admin_gets_the_card_of_last_week(self, promoted, usage_world, monkeypatch):  # noqa: F811
        import time as clock

        p = promoted
        user = self._holder(p.org_b, shell.ADMIN_PERMISSION, "admin:audit:read")
        began = clock.perf_counter()
        answer = await _feed(p, monkeypatch, user)
        elapsed = clock.perf_counter() - began
        assert answer["sources"]["org_usage"] == "ok", answer["sources"]
        # The member holds no other app, so each other source reads absent.
        assert {k for k, v in answer["sources"].items() if v != "absent"} == {"org_usage"}
        start = (usage_world.monday.date() - timedelta(days=7)).isoformat()
        end = (usage_world.monday.date() - timedelta(days=1)).isoformat()
        card = _card(answer, f"org:usage:{start}")
        assert card["kind"] == "usage_week" and card["app"] == "organization"
        assert card["href"] == f"/settings/organization?tab=usage&start={start}&end={end}"
        facts = card["facts"]
        assert facts["start"] == start and facts["end"] == end
        assert facts["used"] >= 1 and facts["members"] >= 3 and facts["questions"] >= 1
        assert facts["credits"] == "1.5000" and facts["rupees"] == "15.0000"
        # (b): the seeded people are named by their email, and none reaches the card.
        blob = json.dumps(card, default=str).lower()
        for email in (ME, OTHER, PLANLESS):
            assert email.lower() not in blob and email.split("@")[0].lower() not in blob
        assert usage_world.calls == [("usage_members", ME, (date.fromisoformat(start),
                                                            date.fromisoformat(end)))]
        # The feed budget of a provider is 2.0 seconds (§5.8 item 3).
        print(f"\norg_usage feed read: {elapsed * 1000:.0f} ms")

    async def test_a_manager_gets_no_card_and_no_read(self, promoted, usage_world, monkeypatch):  # noqa: F811
        p = promoted
        answer = await _feed(p, monkeypatch, self._holder(p.org_b, shell.ADMIN_PERMISSION))
        assert answer["sources"]["org_usage"] == "absent"
        assert not [c for c in answer["cards"] if c["kind"] == "usage_week"]
        assert usage_world.calls == []

    async def test_an_org_off_the_flag_gets_no_card(self, promoted, usage_world, monkeypatch):  # noqa: F811
        from acb_common.settings import get_settings

        p = promoted
        monkeypatch.setattr(get_settings(), "member_usage_orgs", p.org_a, raising=False)
        user = self._holder(p.org_b, shell.ADMIN_PERMISSION, "admin:audit:read")
        answer = await _feed(p, monkeypatch, user)
        assert answer["sources"]["org_usage"] == "absent"
        assert usage_world.calls == []
