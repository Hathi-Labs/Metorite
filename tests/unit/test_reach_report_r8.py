"""WN-9, R8: the nudge report of one company, on a REAL Postgres
(``proactive_reach.md`` §13.5). Two organizations, as the NON-privileged role
with RLS forced.

Mutations, each red here:

* in ``report._REPORT_SQL`` drop ``state = 'sent'``: ``test_the_counts_of_a_day``;
* in ``report._REPORT_SQL`` drop ``used.last > n.sent_at``: ``test_the_counts_of_a_day``;
* in ``outbox._MARK_OPENED_SQL`` drop the member predicate:
  ``test_a_tap_marks_the_message_of_its_member_once``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException
from gateway.reach import consent, outbox, report
from gateway.reach.item_link import item_key
from gateway.routes import operator
from sqlalchemy import text

from tests.unit.test_shell_needs_r8 import (  # noqa: F401
    _DB_GATE,
    ME,
    OTHER,
    _as_member,
    app_engine,
    promoted,
    seeded,
)

pytestmark = _DB_GATE

#: Noon in India, so that no step of the test crosses its midnight.
NOON = datetime(2026, 12, 20, 6, 30, tzinfo=UTC)
#: A second day, because the tests of this file share one database.
QUIET = NOON - timedelta(days=60)


def _nudge(p, member: str, at: datetime, *, org=None, state="sent", channel="whatsapp",
           opened: bool = False, sid: str = "tasks:x", regime="free_text",
           body: str = "secret words") -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, signal_ids, "
            "dedupe_key, regime, body, state, created_at, sent_at, opened_at) VALUES "
            "(CAST(:o AS uuid), :m, :ch, 'interrupt', ARRAY[:s], :k, :rg, :b, :st, :t, :t, "
            "CASE WHEN :op THEN CAST(:t AS timestamptz) END)"),
            {"o": org or p.org_b, "m": member, "ch": channel, "s": sid, "k": uuid.uuid4().hex,
             "st": state, "t": at, "op": opened, "rg": regime, "b": body})


def _used(p, member: str, at: datetime) -> None:
    """One use at the second *at*. The table keeps the whole minute beside it."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO usage_minute (organization_id, user_id, minute, at, module) "
            "SELECT organization_id, id, date_trunc('minute', CAST(:t AS timestamptz)), "
            "CAST(:t AS timestamptz), 'tasks' FROM app_user "
            "WHERE lower(email) = :m AND organization_id = CAST(:o AS uuid)"),
            {"o": p.org_b, "m": member, "t": at})


async def test_the_counts_of_a_day(promoted, seeded):  # noqa: F811
    p = promoted
    _nudge(p, ME, NOON, opened=True)
    _nudge(p, ME, NOON + timedelta(minutes=5))
    _nudge(p, OTHER, NOON + timedelta(hours=2))
    _nudge(p, ME, NOON, state="failed")
    _nudge(p, ME, NOON, channel="web_push")
    _nudge(p, ME, NOON, org=p.org_a)  # the other company
    _used(p, ME, NOON + timedelta(seconds=40))  # in the minute of the message
    _used(p, OTHER, NOON + timedelta(hours=1))  # before its message
    async with _as_member(p, p.org_b):
        got = await report.nudge_days(p.org_b, 7, now=NOON + timedelta(hours=5))
    assert got == [{"day": NOON.date(), "sent": 3, "members": 2, "opened": 1, "returned": 1,
                    "stopped": 0}]


async def test_a_day_that_nobody_measured_is_null_and_not_zero(promoted, seeded):  # noqa: F811
    _nudge(promoted, ME, QUIET - timedelta(days=2))
    async with _as_member(promoted, promoted.org_b):
        got = await report.nudge_days(promoted.org_b, 7, now=QUIET)
        assert [r["returned"] for r in got] == [None]
        assert await report.nudge_days(promoted.org_b, 2, now=QUIET) == []


async def test_a_measured_day_with_no_use_is_zero(promoted, seeded):  # noqa: F811
    p, day = promoted, NOON - timedelta(days=20)
    _used(p, ME, day - timedelta(days=1))
    _nudge(p, ME, day)
    async with _as_member(p, p.org_b):
        got = await report.nudge_days(p.org_b, 1, now=day)
    assert [r["returned"] for r in got] == [0]


async def test_a_day_is_a_day_in_india(promoted, seeded):  # noqa: F811
    """18:30 UTC is midnight in India. One member with two spellings is one member."""
    p, late = promoted, datetime(2026, 9, 5, 18, 29, tzinfo=UTC)
    _nudge(p, ME, late)
    _nudge(p, ME.upper(), late)
    _nudge(p, ME, late + timedelta(minutes=2))
    _used(p, ME, late + timedelta(minutes=3))
    async with _as_member(p, p.org_b):
        got = await report.nudge_days(p.org_b, 2, now=late + timedelta(hours=1))
    assert [(r["day"].isoformat(), r["sent"], r["members"], r["returned"]) for r in got] == [
        ("2026-09-05", 2, 1, None), ("2026-09-06", 1, 1, 1)]


def test_the_statement_names_the_company_beside_rls(promoted, seeded):  # noqa: F811
    """The admin role passes RLS, so only the statement separates the companies."""
    p, day = promoted, datetime(2026, 8, 3, 6, 30, tzinfo=UTC)
    _nudge(p, ME, day)
    _nudge(p, ME, day, org=p.org_a)
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_b})
        rows = c.execute(text(report._REPORT_SQL), {
            "lo": day - timedelta(hours=1), "hi": day + timedelta(hours=1)}).mappings().all()
        c.execute(text(
            "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, status, "
            "stopped_at) VALUES (CAST(:o AS uuid), 'other@a.test', :w, 'active', :t)"),
            {"o": p.org_a, "w": str(uuid.uuid4().int)[:12], "t": day})
        noes = c.execute(text(consent._NO_DAYS_SQL), {
            "org": p.org_b, "lo": day - timedelta(hours=1), "hi": day + timedelta(hours=1),
            "tz": "Asia/Kolkata"}).all()
    assert [r["sent"] for r in rows] == [1]
    assert noes == []


async def test_the_members_who_said_no(promoted, seeded):  # noqa: F811
    """18:30 UTC is midnight in India. A stop on a day with no message shows too."""
    p, late = promoted, datetime(2026, 7, 5, 18, 29, tzinfo=UTC)

    def link(member: str, at: datetime, *, org=None, status="active", yes=None) -> None:
        with p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                "status, is_current, stopped_at, opted_in_at) VALUES "
                "(CAST(:o AS uuid), :m, :w, :s, false, :t, :y)"),
                {"o": org or p.org_b, "m": member, "w": str(uuid.uuid4().int)[:12],
                 "s": status, "t": at, "y": yes})

    _nudge(p, ME, late)
    # Each member proves one rule, so no link hides the loss of another.
    link(ME, late, yes=late + timedelta(hours=1))  # a later yes keeps the count
    link("gone@a.test", late, status="revoked")  # a removed link keeps its no
    link("two@a.test", late)
    link("TWO@a.test", late, status="revoked")  # the same member, an old phone
    link(OTHER, late - timedelta(minutes=9), status="revoked")  # an earlier no, an old phone
    link(OTHER, late + timedelta(minutes=2))  # the next day, with no message
    link(ME, late, org=p.org_a)  # the other company
    async with _as_member(p, p.org_b):
        got = await report.nudge_days(p.org_b, 2, now=late + timedelta(hours=1))
        before = await report.nudge_days(p.org_b, 7, now=late - timedelta(days=1))
        first = await report.nudge_days(p.org_b, 1, now=late)
    assert [(r["day"].isoformat(), r["sent"], r["returned"], r["stopped"]) for r in got] == [
        ("2026-07-05", 1, None, 3), ("2026-07-06", 0, None, 1)]
    assert before == []
    assert [r["stopped"] for r in first] == [3]  # the later no of OTHER is outside


async def test_a_tap_marks_the_message_of_its_member_once(promoted, seeded):  # noqa: F811
    p, now = promoted, datetime.now(UTC)
    link = f"x\nhttps://a.test/open?item={item_key('tasks:shared')}&org=o"
    _nudge(p, ME, now - timedelta(hours=1), sid="tasks:shared", body=link)
    _nudge(p, OTHER, now - timedelta(minutes=1), sid="tasks:shared", body=link)  # the newer one
    # Two newer messages of the same member that show no link of the item.
    _nudge(p, ME, now - timedelta(minutes=2), sid="tasks:shared")
    _nudge(p, ME, now - timedelta(minutes=1), sid="tasks:shared", body=link, regime="template")
    # A newer message with the link that never went.
    _nudge(p, ME, now, sid="tasks:shared", body=link, state="failed")

    def opened() -> dict:
        with p.admin_engine.begin() as c:
            return {(r[0], r[1] == link, r[2], r[3]): r[4] for r in c.execute(text(
                "SELECT member_email, body, regime, state, opened_at FROM reach_outbox "
                "WHERE 'tasks:shared' = ANY(signal_ids)")).all()}

    async with _as_member(p, p.org_b):
        await outbox.mark_opened(p.org_b, ME, item_key("tasks:shared"))
        first = opened()
        await outbox.mark_opened(p.org_b, ME, item_key("tasks:shared"))
    assert [k for k, at in first.items() if at] == [(ME, True, "free_text", "sent")]
    assert opened() == first


async def test_the_door_is_off_until_a_deployment_names_it(promoted, seeded, monkeypatch):  # noqa: F811
    monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", "t" * 40)
    monkeypatch.delenv("GATEWAY_OPERATOR_ACTS", raising=False)
    for token, code in ((None, 401), ("t" * 40, 403)):
        with pytest.raises(HTTPException) as err:
            await operator.read_nudge_report("acme", 7, token)
        assert err.value.status_code == code
    monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", "nudge_report")

    async def org_of(slug: str) -> str:
        return promoted.org_b

    monkeypatch.setattr(operator, "_form_org", org_of)
    async with _as_member(promoted, promoted.org_b):
        before = await operator.read_nudge_report("acme", 1, "t" * 40)
    _nudge(promoted, ME, datetime.now(UTC))
    async with _as_member(promoted, promoted.org_b):
        got = await operator.read_nudge_report("acme", 1, "t" * 40)
    assert got["days"][0]["sent"] == sum(d["sent"] for d in before["days"]) + 1
    assert ME not in repr(got) and "secret" not in repr(got)
