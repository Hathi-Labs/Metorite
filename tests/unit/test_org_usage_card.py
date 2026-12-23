"""ORG-USAGE-4a: the weekly usage card of an admin in My Day (``usage_week``).

Spec: ``project-docs/specs/launch_surface.md`` §12.8, ORG-USAGE-4, done-when
(a) to (e). D273. Metorite task 6262.

Hermetic. The provider reads the report of the Usage tab through its one read,
``usage.company_report``, which calls ``_report``. Here ``_report`` is REAL,
and only its session, its SQL and its Console hop are fakes. So a name or an
email in the roster of the fixture reaches the provider as it would on a box.
The route runs whole (``feed.shell_feed``), so the gates of ``held_by`` run
too. The clock is the feed's one clock, frozen through ``needs._now``, as
``TestTheClock`` of ``test_shell_needs.py`` does. The R8 case is in
``test_shell_feed_r8.py`` (``TestTheUsageCardOnARealDatabase``).

**Mutations this suite catches.** Each was run on 2026-12-22, and its test
went red. Commit first, and restore with ``git checkout``.

* M1, (a). ``feed.register(... "org_usage" ...)``: drop
  ``permission="admin:audit:read"``. A manager gets the card:
  ``test_a_a_manager_and_a_member_get_no_card``.
* M2, (a). The same row: drop ``admin=True``, and give the member the audit
  read with no admin floor. ``test_a_the_audit_read_alone_gets_no_card``.
* M3, (b). ``feed._org_usage``: add the names of ``report["rows"]`` to the
  facts of the signal. ``test_b_no_name_or_email_in_any_text``.
* M4, (b). ``feed._org_usage``: add the email of the first row to the title.
  The same test.
* M5, (e). ``feed._org_usage``: drop the check ``isoweekday() != 1``.
  ``test_e_tuesday_to_sunday_give_no_card``.
* M6, (e). ``feed._org_usage``: take the day in UTC, not in India time.
  ``test_e_monday_in_india_gives_the_card[sun-19:00Z]`` and
  ``test_e_tuesday_to_sunday_give_no_card[mon-18:31Z]``.
* M7, fix round 1. ``feed._org_usage``: drop ``console_limit_s``, so the
  hop waits the door's 5.0 s. ``test_a_slow_console_gives_the_card_with_no_credits``.
* M8, fix round 1. ``feed_rank.group``: ``usage_week`` reads ``needs_you``.
  ``test_the_brief_never_takes_the_card``.
* J, fix round 2. ``feed.USAGE_CONSOLE_LIMIT_S = 10.0``.
  ``test_the_card_limit_is_under_the_provider_budget``.
* K, fix round 2. ``usage._intl``: cut ``Decimal(x)`` to 2 places half-even.
  ``test_the_numbers_read_as_the_billing_page_writes_them``.

Task 6482, each run on 2026-12-23:

* N1. ``usage``: remove the finite guard, in ``_intl`` and in
  ``_row_credits``. ``test_a_value_that_is_not_finite_never_raises`` and
  ``test_a_console_value_that_is_not_finite_gives_no_credit_total``.
* N2. ``usage._intl``: ``cut < 0`` for ``cut.is_signed()``, or
  ``usage_rupees_text`` puts the sign after the rupee sign.
  ``test_a_negative_number_reads_as_intl_writes_it``.
"""

from __future__ import annotations

import inspect
import json
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest

pytest.importorskip("gateway.routes.shell", reason="gateway not installed")

from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from gateway.routes.admin import usage
from gateway.routes.shell import feed, feed_rank, needs

from tests.unit.test_shell_feed import _list, fakes, run_feed  # noqa: F401
from tests.unit.test_shell_needs import _freeze

ORG = "00000000-0000-0000-0000-0000000000a1"
ME = "boss@usage.test"
AUDIT = "admin:audit:read"

#: Monday 21 December 2026, 10:00 in India. Last week is 14 to 20 December.
MONDAY = datetime(2026, 12, 21, 4, 30, tzinfo=UTC)
START, END = date(2026, 12, 14), date(2026, 12, 20)
SIGNAL = "org:usage:2026-12-14"
HREF = "/settings/organization?tab=usage&start=2026-12-14&end=2026-12-20"

#: The roster of the fixture. Each name and each email must stay off the card.
PEOPLE = (
    ("asha.rao@usage.test", "Asha Rao", "active"),
    ("Bala.K@usage.test", "Bala Krishnan", "active"),
    ("chitra@usage.test", "Chitra Iyer", "active"),
    ("dev@usage.test", "Devendra", "invited"),
)


#: The real hop, before the fixture fakes it.
_REAL_CONSOLE_CREDITS = usage._console_credits


def _user(*grants: str, email: str = ME, org: str | None = ORG) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=EffectiveAccess(role_granted=frozenset(
                           {"feature:chat", *grants})))


#: The admin holds the admin floor and the audit read, as migration 130 gives.
ADMIN = (needs.ADMIN_PERMISSION, AUDIT)
#: The manager holds the admin floor and not the audit read (§12.4).
MANAGER = (needs.ADMIN_PERMISSION,)


@pytest.fixture
def world(monkeypatch, fakes):  # noqa: F811 - a fixture
    """The flag on, the source listed, the clock on MONDAY, and the reads of
    ``_report`` faked. ``_report`` and the provider's glue are real."""
    w = SimpleNamespace(windows=[], users=[], credits={
        "asha.rao@usage.test": Decimal("2.5"), "bala.k@usage.test": Decimal("10"),
        "unattributed": Decimal("0.25")})
    monkeypatch.setattr(get_settings(), "member_usage_orgs", "*", raising=False)
    _list(monkeypatch, "org_usage")
    _freeze(monkeypatch, MONDAY)

    @asynccontextmanager
    async def session():
        yield object()

    async def org_id(db, user):
        w.users.append(user)
        return ORG

    async def counts(db, org, lo, hi, *, member=None):
        w.windows.append((lo, hi))
        roster = [{"email": e, "email_key": e.lower(), "display_name": n, "status": s}
                  for e, n, s in PEOPLE]
        day = {"days": ["2026-12-15"]}
        return usage._Counts(
            roster=roster,
            asked={"asha.rao@usage.test": {"questions": 7, **day},
                   "bala.k@usage.test": {"questions": 5, **day},
                   "dev@usage.test": {"questions": 2, **day}},
            made={}, built={}, latest={"asha.rao@usage.test": "2026-12-15"})

    async def console(actor, start, end, *, limit_s=None):
        w.windows.append((start, end))
        return w.credits

    monkeypatch.setattr(usage, "_tenant_session", session)
    monkeypatch.setattr(usage, "get_org_id", org_id)
    monkeypatch.setattr(usage, "_read_counts", counts)
    monkeypatch.setattr(usage, "_console_credits", console)
    return w


def _cards(answer: dict) -> list[dict]:
    return [c for c in answer["cards"] if c["kind"] == "usage_week"]


# ── The registry and the kind rows ──────────────────────────────────────────


def test_the_provider_is_feed_only_gated_and_belongs_to_organization(monkeypatch) -> None:
    p = needs.REGISTRY["org_usage"]
    assert p.needs is False and p.gated is True and p.admin is True
    assert p.permission == AUDIT and p.features == ("chat",)
    assert p.kinds == frozenset({"usage_week"}) and p.handled is None
    assert needs.source_app("org_usage") == "organization"
    assert "usage_week" not in needs.KIND_ORDER
    _list(monkeypatch, "")
    assert p not in needs.feed_only_providers()
    _list(monkeypatch, "org_usage")
    assert p in needs.feed_only_providers()


def test_the_kind_is_in_each_place_a_feed_kind_must_be() -> None:
    from gateway.reach import classes

    assert feed_rank.BASE["usage_week"] == 23
    assert feed_rank.group("usage_week", {}, MONDAY, MONDAY.date()) == "fyi"
    assert classes.REACH_CLASS["usage_week"] == "none"
    assert classes.reach_class({"kind": "usage_week"}, frozenset()) == "none"


def test_the_provider_reads_only_the_company_line() -> None:
    """The source reads the one report, and no row of a member (§12.5)."""
    source = inspect.getsource(feed._org_usage)
    assert "usage.company_report(" in source and 'report["company"]' in source
    assert '"rows"' not in source and "text(" not in source
    assert "_report(admin, start, end, " in inspect.getsource(usage.company_report)
    assert "console_limit_s=USAGE_CONSOLE_LIMIT_S" in source


# ── (a) the admin on a Monday, never a manager or a member ──────────────────


def test_a_an_admin_gets_one_card_on_monday(world) -> None:
    answer = run_feed(_user(*ADMIN))
    assert answer["sources"]["org_usage"] == "ok"
    assert answer["source_apps"]["org_usage"] == "organization"
    [card] = _cards(answer)
    assert card["signal_id"] == SIGNAL and card["app"] == "organization"
    assert card["group"] == "fyi" and card["why_key"] == "usage_week"
    # Three active members, two used the app. The invited member is not counted.
    assert card["title"] == "2 of 3 members used the app last week"
    assert card["facts"] == {"start": "2026-12-14", "end": "2026-12-20", "members": 3,
                             "used": 2, "questions": 12, "credits": "12.7500",
                             "rupees": "127.5000"}
    assert card["why"] == "12.8 credits (\u20b9127.50) \u00b7 12 questions \u00b7 14 to 20 Dec."
    assert card["expires_at"] == "2026-12-22T00:00:00+05:30"
    assert world.users and world.users[0].email == ME


def test_a_the_owner_wildcard_gets_the_card(world) -> None:
    [card] = _cards(run_feed(_user("*")))
    assert card["signal_id"] == SIGNAL


@pytest.mark.parametrize("grants", [MANAGER, ()], ids=["manager", "member"])
def test_a_a_manager_and_a_member_get_no_card(world, grants) -> None:
    answer = run_feed(_user(*grants))
    assert answer["sources"]["org_usage"] == "absent"
    assert _cards(answer) == [] and world.windows == []


def test_a_the_audit_read_alone_gets_no_card(world) -> None:
    """The report route needs the admin floor too (``require_admin_user``)."""
    answer = run_feed(_user(AUDIT))
    assert answer["sources"]["org_usage"] == "absent"
    assert _cards(answer) == []


def test_a_an_unlisted_source_never_runs(world, monkeypatch) -> None:
    _list(monkeypatch, "")
    answer = run_feed(_user(*ADMIN))
    assert "org_usage" not in answer["sources"] and _cards(answer) == []
    assert world.windows == []


# ── (b) no name and no email ────────────────────────────────────────────────


def test_b_no_name_or_email_in_any_text(world) -> None:
    [card] = _cards(run_feed(_user(*ADMIN)))
    blob = json.dumps(card, default=str, ensure_ascii=False).lower()
    for email, name, _status in PEOPLE:
        assert email.lower() not in blob
        assert email.split("@")[0].lower() not in blob
        for word in name.lower().split():
            assert word not in blob, word
    assert "@" not in blob.replace(HREF.lower(), "")
    assert set(card["facts"]) == {"start", "end", "members", "used", "questions",
                                  "credits", "rupees"}
    assert set(card["entity"]) == {"type", "id", "label"}
    assert card["entity"]["id"] == "2026-12-14"


def test_b_no_credits_gives_no_rupees(world) -> None:
    world.credits = None
    [card] = _cards(run_feed(_user(*ADMIN)))
    assert card["facts"]["credits"] is None and card["facts"]["rupees"] is None
    assert "\u20b9" not in card["why"]
    assert card["why"] == "12 questions \u00b7 14 to 20 Dec. No credit total from billing."


# ── (c) the flag ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("orgs", ["", "00000000-0000-0000-0000-0000000000b2"],
                         ids=["empty", "another-org"])
def test_c_an_org_off_the_flag_gets_no_card(world, monkeypatch, orgs) -> None:
    monkeypatch.setattr(get_settings(), "member_usage_orgs", orgs, raising=False)
    answer = run_feed(_user(*ADMIN))
    assert answer["sources"]["org_usage"] == "absent"
    assert _cards(answer) == [] and world.windows == []


# ── (d) the week of the link ────────────────────────────────────────────────


def test_d_the_link_holds_monday_to_sunday_of_last_week(world) -> None:
    [card] = _cards(run_feed(_user(*ADMIN)))
    assert card["href"] == HREF
    assert [(a["id"], a["way"], a["href"]) for a in card["acts"]] == [
        ("open-usage", "open", HREF)]
    assert START.isoweekday() == 1 and END.isoweekday() == 7
    # The report read the same week: the India cut of the SQL, and the Console days.
    lo, hi = world.windows[0]
    assert lo.isoformat() == "2026-12-14T00:00:00+05:30"
    assert hi.isoformat() == "2026-12-21T00:00:00+05:30"
    assert world.windows[1] == (START, END)


# ── (e) Monday in India only ────────────────────────────────────────────────


@pytest.mark.parametrize("instant", [
    datetime(2026, 12, 20, 19, 0, tzinfo=UTC),     # Sunday 19:00 UTC: Monday 00:30 in India
    datetime(2026, 12, 21, 4, 30, tzinfo=UTC),     # Monday 10:00 in India
    datetime(2026, 12, 21, 18, 29, tzinfo=UTC),    # Monday 23:59 in India
], ids=["sun-19:00Z", "mon-10:00", "mon-18:29Z"])
def test_e_monday_in_india_gives_the_card(world, monkeypatch, instant) -> None:
    _freeze(monkeypatch, instant)
    [card] = _cards(run_feed(_user(*ADMIN)))
    assert card["signal_id"] == SIGNAL and card["href"] == HREF


@pytest.mark.parametrize("instant", [
    datetime(2026, 12, 20, 18, 29, tzinfo=UTC),    # Sunday 23:59 in India
    datetime(2026, 12, 21, 18, 31, tzinfo=UTC),    # Tuesday 00:01 in India
    datetime(2026, 12, 22, 6, 30, tzinfo=UTC),     # Tuesday
    datetime(2026, 12, 23, 6, 30, tzinfo=UTC),     # Wednesday
    datetime(2026, 12, 24, 6, 30, tzinfo=UTC),     # Thursday
    datetime(2026, 12, 25, 6, 30, tzinfo=UTC),     # Friday
    datetime(2026, 12, 26, 6, 30, tzinfo=UTC),     # Saturday
    datetime(2026, 12, 27, 6, 30, tzinfo=UTC),     # Sunday
], ids=["sun-18:29Z", "mon-18:31Z", "tue", "wed", "thu", "fri", "sat", "sun"])
def test_e_tuesday_to_sunday_give_no_card(world, monkeypatch, instant) -> None:
    _freeze(monkeypatch, instant)
    answer = run_feed(_user(*ADMIN))
    # No card, and the source reads ok: a day with no card is no fault.
    assert answer["sources"]["org_usage"] == "ok"
    assert _cards(answer) == [] and world.windows == []


def test_the_week_of_one_member_reads_in_the_singular(world, monkeypatch) -> None:
    async def one(db, org, lo, hi, *, member=None):
        return usage._Counts(roster=[{"email": "x@usage.test", "email_key": "x@usage.test",
                                      "display_name": "X", "status": "active"}],
                             asked={"x@usage.test": {"questions": 1, "days": ["2026-12-15"]}},
                             made={}, built={}, latest={})

    monkeypatch.setattr(usage, "_read_counts", one)
    world.credits = {}
    [card] = _cards(run_feed(_user(*ADMIN)))
    assert card["title"] == "1 of 1 member used the app last week"
    assert card["why"] == "0 credits (\u20b90.00) \u00b7 1 question \u00b7 14 to 20 Dec."


# ── Fix round 1 ─────────────────────────────────────────────────────────────


def test_a_slow_console_gives_the_card_with_no_credits(world, monkeypatch) -> None:
    """The Console hop sleeps past the limit of the card. The card still shows,
    with no credit total, and the source reads ok. The real ``_console_credits``
    runs, with the door faked to sleep."""
    import asyncio
    import time as clock

    async def slow(door, *, actor_email, scope=None, window=None):
        await asyncio.sleep(5.0)
        return 200, {"rows": [], "windowDays": 7}

    monkeypatch.setattr(usage, "_console_credits", _REAL_CONSOLE_CREDITS)
    monkeypatch.setattr(usage, "billing_read_on_console", slow)
    monkeypatch.setattr(usage, "is_wired", lambda: True)
    monkeypatch.setattr(feed, "USAGE_CONSOLE_LIMIT_S", 0.2)
    began = clock.perf_counter()
    answer = run_feed(_user(*ADMIN))
    assert clock.perf_counter() - began < 1.5
    assert answer["sources"]["org_usage"] == "ok"
    [card] = _cards(answer)
    assert card["facts"]["credits"] is None and card["facts"]["rupees"] is None
    assert card["why"] == "12 questions \u00b7 14 to 20 Dec. No credit total from billing."


def test_the_card_limit_is_under_the_provider_budget() -> None:
    """R7: the Console limit of the card stays under the feed's limit of a
    provider, so a slow Console never fails the source."""
    assert feed.USAGE_CONSOLE_LIMIT_S < feed.FEED_PROVIDER_TIMEOUT_S
    assert feed.USAGE_CONSOLE_LIMIT_S <= 1.0


def test_the_tab_keeps_the_door_wait() -> None:
    """With no limit, ``_console_credits`` waits on the door as before."""
    assert "console_limit_s: float | None = None" in inspect.getsource(usage._report)
    assert "limit_s: float | None = None" in inspect.getsource(_REAL_CONSOLE_CREDITS)
    assert "console_limit_s=" not in inspect.getsource(usage.usage_members)
    assert "console_limit_s=" not in inspect.getsource(usage.usage_members_csv)


#: The outputs of ``formatCredits`` and ``formatRupees`` of
#: ``workbench/control_plane/src/app/settings/billing/lib/billing.ts``, from:
#: node -e 'const r=a=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",
#:   maximumFractionDigits:2}).format(a);const c=x=>new Intl.NumberFormat("en-IN",
#:   {maximumFractionDigits:Math.abs(x)<100&&!Number.isInteger(x)?1:0}).format(x);
#:   for(const x of [12.75,1234.5,0,1234567.5,99.95,0.25])
#:   console.log(JSON.stringify([x,c(x),r(x*10)]))'
BILLING_TS = [
    ("12.75", "12.8", "\u20b9127.50"),
    ("1234.5", "1,235", "\u20b912,345.00"),
    ("0", "0", "\u20b90.00"),
    ("1234567.5", "12,34,568", "\u20b91,23,45,675.00"),
    ("99.95", "100", "\u20b9999.50"),
    ("0.25", "0.3", "\u20b92.50"),
    # Fix round 2: two ties where the exact Decimal cut gives another paisa.
    ("0.9685", "1", "\u20b99.69"),
    ("1.4255", "1.4", "\u20b914.25"),
    ("120.9975", "121", "\u20b91,209.98"),
    ("3.1115", "3.1", "\u20b931.12"),
]


#: Fix round 2. The text matched node on 50,007 values, 0 mismatches
#: (2026-12-22), 50,000 random 4-place values up to 10**11 plus the ties
#: above. The scripts stay out of the repo. The node half, with vals.json a
#: JSON list of 4-place texts:
#:   node -e 'const fs=require("fs");const v=JSON.parse(fs.readFileSync("vals.json"));
#:   const r=a=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",
#:   maximumFractionDigits:2}).format(a);const c=x=>new Intl.NumberFormat("en-IN",
#:   {maximumFractionDigits:Math.abs(x)<100&&!Number.isInteger(x)?1:0}).format(x);
#:   fs.writeFileSync("node.json",JSON.stringify(v.map(s=>[s,c(+s),r(+s*10)])))'
#: The Python half compares each row with usage.usage_credits_text(s) and
#: usage.usage_rupees_text(s).


@pytest.mark.parametrize("credits,shown,rupees", BILLING_TS)
def test_the_numbers_read_as_the_billing_page_writes_them(credits, shown, rupees) -> None:
    value = Decimal(credits)
    assert usage.usage_credits_text(value) == shown
    assert usage.usage_rupees_text(value) == rupees
    assert usage.usage_credits_text(credits) == shown  # the 4-place text of the report


#: Task 6482. Negative totals, from ``formatCredits`` and ``formatRupees`` of
#: ``billing.ts`` in node 20.20.2:
#: node -e 'const r=a=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",
#:   maximumFractionDigits:2}).format(a);const c=x=>new Intl.NumberFormat("en-IN",
#:   {maximumFractionDigits:Math.abs(x)<100&&!Number.isInteger(x)?1:0}).format(x);
#:   for(const s of ["-1.5","-0.04","-0.0000","-12345.678","-0.9685","-1234567.5"])
#:   console.log(JSON.stringify([s,c(Number(s)),r(Number(s)*10)]))'
NEGATIVE_TS = [
    ("-1.5", "-1.5", "-\u20b915.00"),
    ("-0.04", "-0", "-\u20b90.40"),
    ("-0.0000", "-0", "-\u20b90.00"),
    ("-12345.678", "-12,346", "-\u20b91,23,456.78"),
    ("-0.9685", "-1", "-\u20b99.69"),
    ("-1234567.5", "-12,34,568", "-\u20b91,23,45,675.00"),
]


@pytest.mark.parametrize("credits,shown,rupees", NEGATIVE_TS)
def test_a_negative_number_reads_as_intl_writes_it(credits, shown, rupees) -> None:
    assert usage.usage_credits_text(Decimal(credits)) == shown
    assert usage.usage_rupees_text(Decimal(credits)) == rupees


#: The same node command, for NaN and the two infinities. ``sNaN`` is no
#: JavaScript value, and it reads as NaN.
NOT_FINITE = [
    ("NaN", "NaN", "\u20b9NaN"),
    ("sNaN", "NaN", "\u20b9NaN"),
    ("Infinity", "\u221e", "\u20b9\u221e"),
    ("-Infinity", "-\u221e", "-\u20b9\u221e"),
]


@pytest.mark.parametrize("credits,shown,rupees", NOT_FINITE)
def test_a_value_that_is_not_finite_never_raises(credits, shown, rupees) -> None:
    assert usage.usage_credits_text(Decimal(credits)) == shown
    assert usage.usage_rupees_text(Decimal(credits)) == rupees
    facts = {"start": "2026-12-14", "end": "2026-12-20", "questions": 12,
             "credits": credits}
    assert feed._usage_week_line(facts) == (
        "12 questions \u00b7 14 to 20 Dec. No credit total from billing.")


@pytest.mark.parametrize("credits", ["NaN", "sNaN", "Infinity", "-Infinity",
                                     float("nan"), float("inf")])
def test_a_console_value_that_is_not_finite_gives_no_credit_total(
        world, monkeypatch, credits) -> None:
    """The real ``_console_credits`` runs on a faked door. One bad row makes
    the whole answer no answer, so the card has no total and the source is ok."""
    async def door(door, *, actor_email, scope=None, window=None):
        return 200, {"windowDays": 7, "rows": [
            {"member": "asha.rao@usage.test", "credits": "2.5"},
            {"member": "bala.k@usage.test", "credits": credits}]}

    monkeypatch.setattr(usage, "_console_credits", _REAL_CONSOLE_CREDITS)
    monkeypatch.setattr(usage, "billing_read_on_console", door)
    monkeypatch.setattr(usage, "is_wired", lambda: True)
    answer = run_feed(_user(*ADMIN))
    assert answer["sources"]["org_usage"] == "ok"
    [card] = _cards(answer)
    assert card["facts"]["credits"] is None and card["facts"]["rupees"] is None
    assert card["why"] == "12 questions \u00b7 14 to 20 Dec. No credit total from billing."


@pytest.mark.parametrize("credits", ["NaN", "Infinity", "-Infinity"])
def test_the_own_read_takes_no_value_that_is_not_finite(monkeypatch, credits) -> None:
    """The member's own page reads the same Console value (``_own_credits``)."""
    import asyncio

    async def door(door, *, actor_email, scope=None, window=None):
        return 200, {"windowDays": 7, "member": ME, "rows": [{"credits": credits}]}

    monkeypatch.setattr(usage, "billing_read_on_console", door)
    monkeypatch.setattr(usage, "is_wired", lambda: True)
    assert asyncio.run(usage._own_credits(ME, START, END)) is None


def test_the_brief_never_takes_the_card() -> None:
    """The group ``fyi`` keeps the card out of the brief, not the reach class.
    A move of the group to Now or Needs you turns this red."""
    from zoneinfo import ZoneInfo

    from gateway.brief import gather
    from gateway.reach import plan

    tz = ZoneInfo(usage.REPORT_TZ)
    signal = feed._usage_week_signal({"members": 3, "used": 2, "questions": 9,
                                      "credits": "1.5000"}, START, END, tz)
    [card] = feed.build_cards([signal], MONDAY, tz, MONDAY.astimezone(tz).date())
    assert card["kind"] == "usage_week"
    assert plan.brief_items([card]) == []
    assert gather.claims([card], MONDAY) == []


def test_the_cache_key_holds_the_usage_flag(monkeypatch) -> None:
    """An org that leaves MEMBER_USAGE_ORGS gets a new key, so a stored card
    drops at the next read. Only while ``org_usage`` is listed."""
    from gateway.routes.shell import cache

    user = _user(*ADMIN)
    _list(monkeypatch, "org_usage")
    monkeypatch.setattr(get_settings(), "member_usage_orgs", "*", raising=False)
    on = cache.features_hash(user)
    monkeypatch.setattr(get_settings(), "member_usage_orgs", "", raising=False)
    off = cache.features_hash(user)
    assert on != off
    _list(monkeypatch, "")
    unlisted_off = cache.features_hash(user)
    monkeypatch.setattr(get_settings(), "member_usage_orgs", "*", raising=False)
    assert cache.features_hash(user) == unlisted_off
